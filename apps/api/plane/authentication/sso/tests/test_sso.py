# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import json
import time
from django.utils.timezone import now as time_now
from unittest import mock
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from django.core.cache import cache
from django.test import Client

from plane.authentication.sso import groups, ldap, oidc
from plane.db.models import Project, ProjectMember, User, Workspace, WorkspaceMember
from plane.license.models import Instance

ISSUER = "https://idp.example.test/realms/plane"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
DOC = {
    "issuer": ISSUER,
    "authorization_endpoint": ISSUER + "/auth",
    "token_endpoint": ISSUER + "/token",
    "jwks_uri": ISSUER + "/certs",
}
CFG = {
    "IS_OIDC_ENABLED": "1", "OIDC_ISSUER": ISSUER, "OIDC_CLIENT_ID": "plane", "OIDC_CLIENT_SECRET": "s3cret",
    "OIDC_SCOPES": "openid email profile", "OIDC_GROUPS_CLAIM": "groups",
    "OIDC_GROUP_MAPPING": json.dumps({
        "plane-admins": {"workspace": "sso-ws", "role": 20},
        "customers": {"workspace": "sso-ws", "role": 5, "projects": ["SSO"], "project_role": 5},
    }),
}


@pytest.fixture
def world(db):
    owner = User.objects.create(email="owner@sso.test", username="owner_sso")
    ws = Workspace.objects.create(name="SSO WS", slug="sso-ws", owner=owner)
    WorkspaceMember.objects.create(workspace=ws, member=owner, role=20)
    project = Project.objects.create(name="SSO", identifier="SSO", workspace=ws)
    Instance.objects.create(instance_name="t", instance_id="t1", current_version="1", latest_version="1",
                            is_setup_done=True, last_checked_at=time_now())
    cache.clear()
    return {"ws": ws, "project": project}


def id_token(**over):
    now = int(time.time())
    claims = {"iss": ISSUER, "aud": "plane", "sub": "u-1", "iat": now, "exp": now + 300, "nonce": "N1",
              "email": "alice@corp.test", "email_verified": True, "name": "Alice Doe", "groups": ["customers"]}
    claims.update(over)
    return jwt.encode(claims, KEY, algorithm="RS256", headers={"kid": "k1"})


class FakeJWKClient:
    def __init__(self, *a, **k):
        pass

    def get_signing_key_from_jwt(self, token):
        return mock.Mock(key=KEY.public_key())


def callback(tok, nonce="N1"):
    c = Client()
    s = c.session
    s["state"], s["oidc_nonce"], s["oidc_verifier"] = "ST", nonce, "v" * 64
    s.save()
    with mock.patch.object(oidc, "get_oidc_config", return_value=CFG),          mock.patch.object(oidc, "discover", return_value=DOC),          mock.patch.object(oidc.jwt, "PyJWKClient", FakeJWKClient),          mock.patch.object(oidc.OIDCProvider, "get_user_token",
                           return_value={"id_token": tok, "access_token": "at", "expires_in": 60}),          mock.patch("plane.authentication.adapter.base.Adapter.download_and_upload_avatar", return_value=None):
        return c, c.get("/auth/oidc/callback/?code=abc&state=ST", HTTP_USER_AGENT="pytest")


@pytest.mark.django_db
def test_initiate_redirects_to_idp_with_pkce_and_nonce(world):
    c = Client()
    with mock.patch.object(oidc, "get_oidc_config", return_value=CFG), mock.patch.object(oidc, "discover",
                                                                                         return_value=DOC):
        r = c.get("/auth/oidc/")
    assert r.status_code == 302 and r["Location"].startswith(ISSUER + "/auth?")
    q = parse_qs(urlparse(r["Location"]).query)
    assert q["code_challenge_method"] == ["S256"] and q["nonce"] and q["state"] and q["client_id"] == ["plane"]
    assert c.session["oidc_nonce"] == q["nonce"][0]


@pytest.mark.django_db
def test_callback_creates_user_logs_in_and_maps_groups(world):
    c, r = callback(id_token(groups=["plane-admins", "customers", "unmapped"]))
    assert r.status_code == 302 and "error_code" not in r["Location"], r["Location"]
    user = User.objects.get(email="alice@corp.test")
    assert c.session["_auth_user_id"] == str(user.pk)
    assert WorkspaceMember.objects.get(workspace=world["ws"], member=user).role == 20  # highest wins
    assert ProjectMember.objects.get(project=world["project"], member=user).role == 5


@pytest.mark.django_db
def test_wrong_nonce_unverified_email_and_bad_audience_are_refused(world):
    for tok in (id_token(nonce="OTHER"), id_token(email_verified=False), id_token(aud="someone-else")):
        c, r = callback(tok)
        assert "error_code" in r["Location"], r["Location"]
        assert "_auth_user_id" not in c.session
    assert not User.objects.filter(email="alice@corp.test").exists()


@pytest.mark.django_db
def test_group_mapping_never_lowers_or_touches_owner(world):
    user = User.objects.create(email="bob@corp.test", username="bob")
    WorkspaceMember.objects.create(workspace=world["ws"], member=user, role=20)
    groups.apply_group_mapping(user, ["customers"], CFG["OIDC_GROUP_MAPPING"])
    assert WorkspaceMember.objects.get(workspace=world["ws"], member=user).role == 20
    owner = world["ws"].owner
    groups.apply_group_mapping(owner, ["customers"], CFG["OIDC_GROUP_MAPPING"])
    assert WorkspaceMember.objects.get(workspace=world["ws"], member=owner).role == 20
    assert groups.apply_group_mapping(owner, ["plane-admins"], CFG["OIDC_GROUP_MAPPING"]) == []


def test_bad_mapping_json_is_ignored():
    assert groups.parse_mapping("{not json") == {}
    assert groups.desired_memberships(["x"], {"x": {"role": 15}}) == ({}, {})


@pytest.mark.django_db
def test_ldap_is_off_without_library(world):
    c = Client()
    with mock.patch.object(ldap, "ldap3_available", return_value=False), mock.patch.object(
        ldap, "get_ldap_config", return_value={**{k: "" for k in ldap.KEYS}, "IS_LDAP_ENABLED": "1",
                                              "LDAP_SERVER_URI": "ldap://x", "LDAP_USER_BASE": "dc=x"}):
        r = c.post("/auth/ldap/sign-in/", {"username": "a", "password": "b"})
    assert r.status_code == 302 and "error_code=5310" in r["Location"]


def test_ldap_group_cn():
    assert ldap.cn_of("CN=plane-admins,OU=Groups,DC=x,DC=y") == "plane-admins"
