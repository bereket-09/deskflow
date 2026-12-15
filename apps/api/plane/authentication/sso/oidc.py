# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Generic OpenID Connect sign-in (authorization code flow + PKCE + nonce).

Works with any compliant IdP (Keycloak, Azure AD / Entra, Google Workspace, Okta, Authentik...). The ID token is
verified against the provider's JWKS with PyJWT (signature, issuer, audience, expiry, nonce). An unverified
e-mail is refused.
"""

import base64
import hashlib
import os
import secrets
from datetime import datetime, timedelta
from urllib.parse import urlencode, urlparse

import jwt
import pytz
import requests
from django.core.cache import cache

from plane.authentication.adapter.error import AUTHENTICATION_ERROR_CODES, AuthenticationException
from plane.authentication.adapter.oauth import OauthAdapter
from plane.license.utils.instance_value import get_configuration_value

from .groups import apply_group_mapping

ALLOWED_ALGS = ["RS256", "RS384", "RS512", "ES256", "ES384", "PS256"]
TIMEOUT = 10


def _err(code):
    return AuthenticationException(error_code=AUTHENTICATION_ERROR_CODES[code], error_message=code)


def get_oidc_config():
    keys = ["IS_OIDC_ENABLED", "OIDC_ISSUER", "OIDC_CLIENT_ID", "OIDC_CLIENT_SECRET", "OIDC_SCOPES",
            "OIDC_GROUPS_CLAIM", "OIDC_GROUP_MAPPING"]
    defaults = {"IS_OIDC_ENABLED": "0", "OIDC_SCOPES": "openid email profile", "OIDC_GROUPS_CLAIM": "groups"}
    vals = get_configuration_value([{"key": k, "default": os.environ.get(k, defaults.get(k, ""))} for k in keys])
    return dict(zip(keys, vals))


def is_oidc_configured(cfg):
    return cfg["IS_OIDC_ENABLED"] == "1" and bool(cfg["OIDC_ISSUER"] and cfg["OIDC_CLIENT_ID"] and cfg["OIDC_CLIENT_SECRET"])


def pkce_pair():
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def discover(issuer):
    issuer = issuer.rstrip("/")
    key = "oidc:discovery:" + hashlib.sha256(issuer.encode()).hexdigest()
    doc = cache.get(key)
    if doc:
        return doc
    try:
        r = requests.get(f"{issuer}/.well-known/openid-configuration", timeout=TIMEOUT)
        r.raise_for_status()
        doc = r.json()
    except (requests.RequestException, ValueError):
        raise _err("OIDC_PROVIDER_ERROR")
    for need in ("authorization_endpoint", "token_endpoint", "jwks_uri", "issuer"):
        if not doc.get(need):
            raise _err("OIDC_PROVIDER_ERROR")
    cache.set(key, doc, 3600)
    return doc


class OIDCProvider(OauthAdapter):
    provider = "oidc"

    def __init__(self, request, code=None, state=None, nonce=None, verifier=None, callback=None):
        cfg = get_oidc_config()
        if not is_oidc_configured(cfg):
            raise _err("OIDC_NOT_CONFIGURED")
        issuer = cfg["OIDC_ISSUER"].strip().rstrip("/")
        if urlparse(issuer).scheme not in ("https", "http"):
            raise _err("OIDC_NOT_CONFIGURED")
        self.cfg = cfg
        self.doc = discover(issuer)
        self.expected_issuer = issuer
        self.nonce = nonce
        self.verifier = verifier
        scope = " ".join(dict.fromkeys(("openid " + cfg["OIDC_SCOPES"]).split()))
        redirect_uri = f"{'https' if request.is_secure() else 'http'}://{request.get_host()}/auth/oidc/callback/"
        params = {"client_id": cfg["OIDC_CLIENT_ID"], "response_type": "code", "scope": scope,
                  "redirect_uri": redirect_uri, "state": state, "nonce": nonce}
        if verifier:
            params["code_challenge"] = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
            params["code_challenge_method"] = "S256"
        auth_url = f"{self.doc['authorization_endpoint']}?{urlencode(params)}"
        super().__init__(request, self.provider, cfg["OIDC_CLIENT_ID"], scope, redirect_uri, auth_url,
                         self.doc["token_endpoint"], self.doc.get("userinfo_endpoint", ""), cfg["OIDC_CLIENT_SECRET"],
                         code, callback=callback)
        self.groups = []

    def authentication_error_code(self):
        return "OIDC_PROVIDER_ERROR"

    def set_token_data(self):
        data = {"code": self.code, "client_id": self.client_id, "client_secret": self.client_secret,
                "redirect_uri": self.redirect_uri, "grant_type": "authorization_code"}
        if self.verifier:
            data["code_verifier"] = self.verifier
        tok = self.get_user_token(data=data, headers={"Accept": "application/json"})
        if not tok.get("id_token"):
            raise _err("OIDC_PROVIDER_ERROR")
        super().set_token_data({
            "access_token": tok.get("access_token"),
            "refresh_token": tok.get("refresh_token"),
            "access_token_expired_at": (datetime.now(tz=pytz.utc) + timedelta(seconds=int(tok["expires_in"]))
                                        if tok.get("expires_in") else None),
            "refresh_token_expired_at": None,
            "id_token": tok["id_token"],
        })

    def verify_id_token(self):
        try:
            key = jwt.PyJWKClient(self.doc["jwks_uri"], timeout=TIMEOUT).get_signing_key_from_jwt(
                self.token_data["id_token"]
            )
            claims = jwt.decode(
                self.token_data["id_token"], key.key, algorithms=ALLOWED_ALGS, audience=self.client_id,
                issuer=self.doc["issuer"], options={"require": ["exp", "iat", "iss", "aud", "sub"]}, leeway=60,
            )
        except (jwt.PyJWTError, requests.RequestException):
            self.logger.warning("OIDC id_token verification failed")
            raise _err("OIDC_PROVIDER_ERROR")
        if self.doc["issuer"].rstrip("/") != self.expected_issuer and "{tenantid}" not in self.doc["issuer"]:
            raise _err("OIDC_PROVIDER_ERROR")
        if not self.nonce or not secrets.compare_digest(str(claims.get("nonce", "")), self.nonce):
            raise _err("OIDC_PROVIDER_ERROR")
        return claims

    def set_user_data(self):
        claims = self.verify_id_token()
        needs_userinfo = not claims.get("email") and self.userinfo_url and self.token_data.get("access_token")
        if needs_userinfo:
            info = self.get_user_response()
            if info.get("sub") != claims["sub"]:
                raise _err("OIDC_PROVIDER_ERROR")
            claims = {**claims, **{k: v for k, v in info.items() if k not in claims}}
        email = claims.get("email")
        # Azure AD omits email_verified; it only issues tokens for mailboxes the tenant controls. Everything that
        # states email_verified=false is refused.
        if claims.get("email_verified") is False or str(claims.get("email_verified")).lower() == "false":
            raise _err("OAUTH_PROVIDER_UNVERIFIED_EMAIL")
        group_claim = self.cfg["OIDC_GROUPS_CLAIM"] or "groups"
        groups = claims.get(group_claim) or []
        self.groups = [str(g) for g in groups] if isinstance(groups, list) else [str(groups)]
        name = claims.get("name") or ""
        first = claims.get("given_name") or (name.split(" ")[0] if name else "")
        last = claims.get("family_name") or (" ".join(name.split(" ")[1:]) if name else "")
        super().set_user_data({
            "email": email,
            "user": {"provider_id": str(claims["sub"]), "email": email, "avatar": claims.get("picture") or "",
                     "first_name": first, "last_name": last, "is_password_autoset": True},
        })

    def complete_login_or_signup(self):
        user = super().complete_login_or_signup()
        apply_group_mapping(user, self.groups, self.cfg["OIDC_GROUP_MAPPING"], request=self.request)
        return user
