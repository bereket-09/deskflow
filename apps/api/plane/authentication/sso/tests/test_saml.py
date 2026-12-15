# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""SAML sign-in against a throwaway test IdP (key + certificate are generated at test time, nothing leaves the box)."""

import base64
import datetime
import json
import zlib
from unittest import mock
from urllib.parse import parse_qs, urlparse

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from django.core.cache import cache
from django.test import Client, RequestFactory
from django.utils.timezone import now as time_now

from plane.authentication.sso import saml
from plane.db.models import Project, ProjectMember, User, Workspace, WorkspaceMember
from plane.license.models import Instance

IDP_ENTITY = "https://idp.example.test/metadata"
SP_ENTITY = "http://testserver/auth/saml/metadata/"
ACS = "http://testserver/auth/saml/acs/"
MAPPING = json.dumps({
    "plane-admins": {"workspace": "saml-ws", "role": 20},
    "customers": {"workspace": "saml-ws", "role": 5, "projects": ["SML"], "project_role": 5},
})


def _selfsigned(tmp_path, name):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=1))
            .not_valid_after(datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=2))
            .sign(key, hashes.SHA256()))
    kf, cf = tmp_path / f"{name}.key", tmp_path / f"{name}.crt"
    kf.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                     serialization.NoEncryption()))
    cf.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return str(kf), str(cf)


class TestIdP:
    def __init__(self, tmp_path, name="idp", sp_entity=SP_ENTITY, lifetime=None):
        from saml2 import BINDING_HTTP_REDIRECT
        from saml2.config import IdPConfig
        from saml2.metadata import entity_descriptor
        from saml2.server import Server

        self.key, self.cert = _selfsigned(tmp_path, name)
        self.sp_metadata = saml.sp_metadata_xml(
            {"SAML_SP_ENTITY_ID": sp_entity, "SAML_IDP_METADATA_XML": self._bootstrap_metadata(),
             "SAML_IDP_METADATA_URL": ""}, RequestFactory().get("/", HTTP_HOST="testserver"))
        conf = IdPConfig().load({
            "entityid": IDP_ENTITY, "xmlsec_binary": "/usr/bin/xmlsec1", "key_file": self.key, "cert_file": self.cert,
            "metadata": {"inline": [self.sp_metadata]},
            "service": {"idp": {
                "endpoints": {"single_sign_on_service": [("https://idp.example.test/sso", BINDING_HTTP_REDIRECT)]},
                "policy": {"default": {"lifetime": lifetime or {"minutes": 10}, "attribute_restrictions": None}},
            }},
        })
        self.server = Server(config=conf)
        self.metadata = str(entity_descriptor(conf))

    def _bootstrap_metadata(self):
        # metadata the SP needs only to be built; the IdP's own metadata replaces it in the real config
        from saml2 import BINDING_HTTP_REDIRECT
        from saml2.config import IdPConfig
        from saml2.metadata import entity_descriptor

        conf = IdPConfig().load({
            "entityid": IDP_ENTITY, "xmlsec_binary": "/usr/bin/xmlsec1", "key_file": self.key, "cert_file": self.cert,
            "service": {"idp": {"endpoints": {"single_sign_on_service": [("https://idp.example.test/sso",
                                                                         BINDING_HTTP_REDIRECT)]}}},
        })
        return str(entity_descriptor(conf))

    def respond(self, in_response_to, attrs, sign_assertion=True, sign_response=False, destination=ACS,
                sp_entity=SP_ENTITY, name_id="alice@corp.test"):
        from saml2.saml import NameID
        from saml2.authn_context import INTERNETPROTOCOLPASSWORD

        resp = self.server.create_authn_response(
            identity=attrs, in_response_to=in_response_to, destination=destination, sp_entity_id=sp_entity,
            name_id=NameID(text=name_id), authn={"class_ref": INTERNETPROTOCOLPASSWORD, "authn_auth": "idp"},
            sign_assertion=sign_assertion, sign_response=sign_response, userid=name_id)
        return str(resp)


@pytest.fixture
def world(db, tmp_path):
    owner = User.objects.create(email="owner@saml.test", username="owner_saml")
    ws = Workspace.objects.create(name="SAML WS", slug="saml-ws", owner=owner)
    WorkspaceMember.objects.create(workspace=ws, member=owner, role=20)
    project = Project.objects.create(name="SML", identifier="SML", workspace=ws)
    Instance.objects.create(instance_name="t", instance_id="t2", current_version="1", latest_version="1",
                            is_setup_done=True, last_checked_at=time_now())
    cache.clear()
    idp = TestIdP(tmp_path)
    cfg = {"IS_SAML_ENABLED": "1", "SAML_IDP_METADATA_URL": "", "SAML_IDP_METADATA_XML": idp.metadata,
           "SAML_SP_ENTITY_ID": "", "SAML_ATTR_EMAIL": "email", "SAML_ATTR_NAME": "name",
           "SAML_ATTR_GROUPS": "groups", "SAML_GROUP_MAPPING": MAPPING}
    with mock.patch.object(saml, "get_saml_config", return_value=cfg), \
            mock.patch("plane.authentication.sso.views.get_saml_config", return_value=cfg), \
            mock.patch("plane.authentication.adapter.base.Adapter.download_and_upload_avatar", return_value=None):
        yield {"ws": ws, "project": project, "idp": idp, "cfg": cfg, "tmp": tmp_path}


ATTRS = {"email": ["alice@corp.test"], "name": ["Alice Doe"], "groups": ["customers"]}


def start(client=None):
    """GET /auth/saml/ -> (client, request id, relay state)"""
    c = client or Client()
    r = c.get("/auth/saml/", HTTP_USER_AGENT="pytest")
    assert r.status_code == 302 and r["Location"].startswith("https://idp.example.test/sso?")
    q = parse_qs(urlparse(r["Location"]).query)
    xml = zlib.decompress(base64.b64decode(q["SAMLRequest"][0]), -15).decode()
    req_id = xml.split(' ID="', 1)[1].split('"', 1)[0]
    return c, req_id, q["RelayState"][0]


def post(c, response_xml, relay):
    return c.post("/auth/saml/acs/", {"SAMLResponse": base64.b64encode(response_xml.encode()).decode(),
                                       "RelayState": relay}, HTTP_USER_AGENT="pytest")


def refused(r):
    assert r.status_code == 302 and "error_code=5321" in r["Location"], r["Location"]
    assert "sessionid" not in r.cookies


@pytest.mark.django_db
def test_valid_signed_assertion_signs_in_and_maps_groups(world):
    c, req_id, relay = start()
    r = post(c, world["idp"].respond(req_id, ATTRS), relay)
    assert r.status_code == 302 and "error_code" not in r["Location"], r["Location"]
    user = User.objects.get(email="alice@corp.test")
    assert user.first_name == "Alice" and user.last_name == "Doe"
    assert c.session.get("_auth_user_id") == str(user.pk)
    assert WorkspaceMember.objects.get(workspace=world["ws"], member=user).role == 5
    assert ProjectMember.objects.get(project=world["project"], member=user).role == 5


@pytest.mark.django_db
def test_admin_group_gets_admin_role(world):
    c, req_id, relay = start()
    r = post(c, world["idp"].respond(req_id, {**ATTRS, "groups": ["plane-admins", "customers"]}), relay)
    assert "error_code" not in r["Location"]
    assert WorkspaceMember.objects.get(workspace=world["ws"], member__email="alice@corp.test").role == 20


@pytest.mark.django_db
def test_unsigned_assertion_refused(world):
    c, req_id, relay = start()
    refused(post(c, world["idp"].respond(req_id, ATTRS, sign_assertion=False), relay))
    assert not User.objects.filter(email="alice@corp.test").exists()


@pytest.mark.django_db
def test_tampered_assertion_refused(world):
    c, req_id, relay = start()
    xml = world["idp"].respond(req_id, {**ATTRS, "groups": ["customers"]})
    assert "customers" in xml
    refused(post(c, xml.replace("customers", "plane-admins"), relay))
    assert not User.objects.filter(email="alice@corp.test").exists()
    c, req_id, relay = start()
    xml = world["idp"].respond(req_id, ATTRS)
    refused(post(c, xml.replace("alice@corp.test", "owner@saml.test"), relay))
    assert not c.session.get("_auth_user_id")


@pytest.mark.django_db
def test_expired_assertion_refused(world, tmp_path):
    idp = TestIdP(tmp_path, name="old", lifetime={"minutes": -30})
    cfg = {**world["cfg"], "SAML_IDP_METADATA_XML": idp.metadata}
    with mock.patch.object(saml, "get_saml_config", return_value=cfg), \
            mock.patch("plane.authentication.sso.views.get_saml_config", return_value=cfg):
        c, req_id, relay = start()
        refused(post(c, idp.respond(req_id, ATTRS), relay))
    assert not User.objects.filter(email="alice@corp.test").exists()


@pytest.mark.django_db
def test_wrong_audience_refused(world, tmp_path):
    other = "https://some-other-sp.example.test/meta"
    idp = TestIdP(tmp_path, name="aud", sp_entity=other)  # the IdP issues for another service provider
    cfg = {**world["cfg"], "SAML_IDP_METADATA_XML": idp.metadata}
    with mock.patch.object(saml, "get_saml_config", return_value=cfg), \
            mock.patch("plane.authentication.sso.views.get_saml_config", return_value=cfg):
        c, req_id, relay = start()
        refused(post(c, idp.respond(req_id, ATTRS, sp_entity=other), relay))
    assert not User.objects.filter(email="alice@corp.test").exists()


@pytest.mark.django_db
def test_replayed_response_refused(world):
    c, req_id, relay = start()
    xml = world["idp"].respond(req_id, ATTRS)
    assert "error_code" not in post(c, xml, relay)["Location"]
    # same POST again (RelayState already consumed)
    refused(post(Client(), xml, relay))
    # the assertion ID is also remembered: a fresh flow cannot reuse it either
    c2, req2, relay2 = start()
    refused(post(c2, xml, relay2))


@pytest.mark.django_db
def test_assertion_id_cache_blocks_reuse_in_same_flow(world):
    """Even with a valid RelayState/InResponseTo, an assertion ID that was already accepted is refused."""
    c, req_id, relay = start()
    xml = world["idp"].respond(req_id, ATTRS)
    import hashlib
    from saml2.time_util import str_to_time  # noqa: F401

    aid = xml.split('<ns0:Assertion', 1)[1].split(' ID="', 1)[1].split('"', 1)[0] if "<ns0:Assertion" in xml else None
    if aid is None:
        aid = xml.split("Assertion ", 1)[1].split('ID="', 1)[1].split('"', 1)[0]
    cache.set("saml:assertion:" + hashlib.sha256(aid.encode()).hexdigest(), 1, 600)
    refused(post(c, xml, relay))


@pytest.mark.django_db
def test_unsolicited_and_unknown_relay_refused(world):
    idp = world["idp"]
    c = Client()
    refused(post(c, idp.respond("id-never-sent", ATTRS), "no-such-relay"))
    c, req_id, relay = start()
    refused(post(c, idp.respond("id-never-sent", ATTRS), relay))  # wrong InResponseTo
    assert not User.objects.filter(email="alice@corp.test").exists()


@pytest.mark.django_db
def test_initiate_disabled_and_metadata(world):
    cfg = {**world["cfg"], "IS_SAML_ENABLED": "0"}
    with mock.patch("plane.authentication.sso.views.get_saml_config", return_value=cfg):
        r = Client().get("/auth/saml/", HTTP_USER_AGENT="pytest")
        assert r.status_code == 302 and "error_code=5320" in r["Location"]
        assert Client().get("/auth/saml/metadata/").status_code == 404
    r = Client().get("/auth/saml/metadata/")
    assert r.status_code == 200 and ACS in r.content.decode() and SP_ENTITY in r.content.decode()
