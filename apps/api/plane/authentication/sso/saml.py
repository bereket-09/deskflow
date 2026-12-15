# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""SAML 2.0 sign-in (SP-initiated, HTTP-Redirect request, HTTP-POST response) on top of pysaml2.

Rules enforced on every response (pysaml2 does the XML signature check through the xmlsec1 binary):
  * the assertion must carry a valid XML signature made with a key from the IdP metadata (unsigned = refused);
  * the response must answer a request we issued (InResponseTo is bound to a single-use RelayState entry kept in
    the cache, so the flow does not depend on the session cookie, which SameSite=Lax withholds on the IdP's POST);
  * Conditions are required: NotBefore / NotOnOrAfter (60 s skew) and an AudienceRestriction naming our entity ID;
  * every accepted assertion ID is remembered until it expires, so the same assertion cannot be used twice.
"""

import calendar
import hashlib
import logging
import os
import shutil
import time
from urllib.parse import urlparse

import requests
from django.core.cache import cache

from plane.authentication.adapter.base import Adapter
from plane.authentication.adapter.error import AUTHENTICATION_ERROR_CODES, AuthenticationException
from plane.license.utils.instance_value import get_configuration_value

from .groups import apply_group_mapping

logger = logging.getLogger("plane.authentication")

KEYS = ["IS_SAML_ENABLED", "SAML_IDP_METADATA_URL", "SAML_IDP_METADATA_XML", "SAML_SP_ENTITY_ID", "SAML_ATTR_EMAIL",
        "SAML_ATTR_NAME", "SAML_ATTR_GROUPS", "SAML_GROUP_MAPPING"]
DEFAULTS = {"IS_SAML_ENABLED": "0", "SAML_ATTR_EMAIL": "email", "SAML_ATTR_NAME": "name",
            "SAML_ATTR_GROUPS": "groups"}
FALLBACK_EMAIL = ("email", "mail", "emailaddress", "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress",
                  "urn:oid:0.9.2342.19200300.100.1.3")
RELAY_TTL = 600
SKEW = 60
MAX_METADATA = 1_000_000
MAX_RESPONSE = 400_000


def _err(code):
    return AuthenticationException(error_code=AUTHENTICATION_ERROR_CODES[code], error_message=code)


def saml2_available():
    try:
        import saml2  # noqa: F401

        return shutil.which("xmlsec1") is not None
    except ImportError:
        return False


def get_saml_config():
    vals = get_configuration_value([{"key": k, "default": os.environ.get(k, DEFAULTS.get(k, ""))} for k in KEYS])
    return dict(zip(KEYS, vals))


def is_saml_configured(cfg):
    return cfg["IS_SAML_ENABLED"] == "1" and bool(cfg["SAML_IDP_METADATA_URL"] or cfg["SAML_IDP_METADATA_XML"]) \
        and saml2_available()


def origin_of(request):
    return f"{'https' if request.is_secure() else 'http'}://{request.get_host()}"


def acs_url(request):
    return f"{origin_of(request)}/auth/saml/acs/"


def sp_entity_id(cfg, request):
    return (cfg["SAML_SP_ENTITY_ID"] or "").strip() or f"{origin_of(request)}/auth/saml/metadata/"


def idp_metadata_xml(cfg):
    xml = (cfg["SAML_IDP_METADATA_XML"] or "").strip()
    if not xml:
        url = (cfg["SAML_IDP_METADATA_URL"] or "").strip()
        if urlparse(url).scheme not in ("https", "http"):
            raise _err("SAML_NOT_CONFIGURED")
        key = "saml:idp-metadata:" + hashlib.sha256(url.encode()).hexdigest()
        xml = cache.get(key)
        if not xml:
            try:
                r = requests.get(url, timeout=10, stream=True)
                r.raise_for_status()
                body = r.raw.read(MAX_METADATA + 1, decode_content=True)
                r.close()
                if len(body) > MAX_METADATA:
                    raise ValueError("metadata too large")
                xml = body.decode("utf-8")
            except (requests.RequestException, ValueError):
                logger.warning("SAML IdP metadata fetch failed")
                raise _err("SAML_PROVIDER_ERROR")
            cache.set(key, xml, 3600)
    return xml


def build_client(cfg, request):
    from saml2 import BINDING_HTTP_POST
    from saml2.client import Saml2Client
    from saml2.config import Config

    acs = acs_url(request)
    conf = Config().load({
        "entityid": sp_entity_id(cfg, request),
        "xmlsec_binary": shutil.which("xmlsec1") or "/usr/bin/xmlsec1",
        "accepted_time_diff": SKEW,
        "allow_unknown_attributes": True,
        "metadata": {"inline": [idp_metadata_xml(cfg)]},
        "service": {"sp": {
            "endpoints": {"assertion_consumer_service": [(acs, BINDING_HTTP_POST)]},
            "allow_unsolicited": False,
            "authn_requests_signed": False,
            "want_assertions_signed": True,
            "want_response_signed": False,
            "want_assertions_or_response_signed": False,
        }},
    })
    return Saml2Client(config=conf)


def sp_metadata_xml(cfg, request):
    from saml2.metadata import entity_descriptor

    client = build_client(cfg, request)
    return str(entity_descriptor(client.config))


def start_login(cfg, request, next_path=None):
    """-> redirect URL to the IdP. Remembers the request ID under a single-use RelayState."""
    from saml2 import BINDING_HTTP_REDIRECT

    import secrets

    try:
        client = build_client(cfg, request)
        relay = secrets.token_urlsafe(24)
        req_id, info = client.prepare_for_authenticate(relay_state=relay, binding=BINDING_HTTP_REDIRECT)
    except AuthenticationException:
        raise
    except Exception:  # noqa: BLE001
        logger.warning("SAML request could not be built", exc_info=True)
        raise _err("SAML_PROVIDER_ERROR")
    location = dict(info["headers"]).get("Location")
    if not location:
        raise _err("SAML_PROVIDER_ERROR")
    cache.set("saml:relay:" + relay, {"id": req_id, "next_path": next_path or "", "host": origin_of(request)},
              RELAY_TTL)
    return location


def pop_relay(relay_state):
    if not relay_state or len(relay_state) > 200:
        return None
    key = "saml:relay:" + relay_state
    data = cache.get(key)
    if data is not None:
        cache.delete(key)  # single use
    return data


def _attrs(assertion):
    """{name or friendly name: [values]} read from the raw attribute statements."""
    out = {}
    for stmt in assertion.attribute_statement or []:
        for attr in stmt.attribute or []:
            values = [v.text.strip() for v in (attr.attribute_value or []) if getattr(v, "text", None)]
            for name in (attr.name, attr.friendly_name):
                if name:
                    out.setdefault(name, []).extend(values)
    return out


def _first(attrs, *names):
    lowered = {k.lower(): v for k, v in attrs.items()}
    for n in names:
        vals = attrs.get(n) or lowered.get(str(n).lower())
        if vals:
            return vals[0]
    return ""


class SAMLProvider(Adapter):
    provider = "saml"

    def __init__(self, request, callback=None):
        super().__init__(request=request, provider=self.provider, callback=callback)
        self.cfg = get_saml_config()
        if not is_saml_configured(self.cfg):
            raise _err("SAML_NOT_CONFIGURED")
        self.groups = []

    def _verify(self, saml_response, req_id):
        from saml2 import BINDING_HTTP_POST

        if not saml_response or len(saml_response) > MAX_RESPONSE:
            raise _err("SAML_PROVIDER_ERROR")
        client = build_client(self.cfg, self.request)
        try:
            resp = client.parse_authn_request_response(saml_response, BINDING_HTTP_POST, outstanding={req_id: "/"})
        except Exception as e:  # noqa: BLE001  (signature, status, lifetime, audience, InResponseTo ...)
            self.logger.warning("SAML response refused: %s: %s", type(e).__name__, str(e)[:200])
            raise _err("SAML_PROVIDER_ERROR")
        if resp is None or not resp.assertion or resp.in_response_to != req_id:
            raise _err("SAML_PROVIDER_ERROR")
        assertion = resp.assertion
        cond = assertion.conditions
        entity = sp_entity_id(self.cfg, self.request)
        audiences = [a.text for r in (cond.audience_restriction or []) for a in (r.audience or [])] if cond else []
        if not cond or not cond.not_on_or_after or entity not in audiences:
            self.logger.warning("SAML assertion without usable Conditions/Audience")
            raise _err("SAML_PROVIDER_ERROR")
        # Replay: an assertion ID is accepted once until it expires.
        from saml2.time_util import str_to_time

        try:
            ttl = max(int(calendar.timegm(str_to_time(cond.not_on_or_after)) - time.time()), 0) + SKEW
        except Exception:  # noqa: BLE001
            raise _err("SAML_PROVIDER_ERROR")
        if not assertion.id or not cache.add("saml:assertion:" + hashlib.sha256(assertion.id.encode()).hexdigest(), 1,
                                             ttl):
            self.logger.warning("SAML assertion replay refused")
            raise _err("SAML_PROVIDER_ERROR")
        return resp

    def authenticate(self, saml_response, relay):
        resp = self._verify(saml_response, relay["id"])
        attrs = _attrs(resp.assertion)
        name_id = str(resp.name_id.text).strip() if resp.name_id is not None and resp.name_id.text else ""
        email = _first(attrs, self.cfg["SAML_ATTR_EMAIL"], *FALLBACK_EMAIL) or (name_id if "@" in name_id else "")
        groups = []
        for n in (self.cfg["SAML_ATTR_GROUPS"] or "groups",):
            groups += attrs.get(n) or next((v for k, v in attrs.items() if k.lower() == n.lower()), [])
        self.groups = list(dict.fromkeys(groups))
        name = _first(attrs, self.cfg["SAML_ATTR_NAME"]) or " ".join(
            x for x in (_first(attrs, "givenName", "firstName"), _first(attrs, "sn", "surname", "lastName")) if x)
        first, _, last = name.partition(" ")
        self.user_data = {
            "email": email,
            "user": {"provider_id": name_id or email, "email": email, "avatar": "", "first_name": first,
                     "last_name": last, "is_password_autoset": True},
        }
        user = self.complete_login_or_signup()
        apply_group_mapping(user, self.groups, self.cfg["SAML_GROUP_MAPPING"], request=self.request)
        return user
