# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import os


def _v(key, default="", category="SSO", encrypted=False):
    return {"key": key, "value": os.environ.get(key, default), "category": category, "is_encrypted": encrypted}


# fork: generic OIDC (Keycloak, Azure AD, Google Workspace, Okta...) and LDAP / Active Directory sign-in.
# OIDC_GROUP_MAPPING / LDAP_GROUP_MAPPING are JSON: {"group name": {"workspace": "slug", "role": 15,
# "projects": ["ABC"], "project_role": 15}}
extended_config_variables = [
    _v("IS_OIDC_ENABLED", "0", "OIDC"),
    _v("OIDC_ISSUER", "", "OIDC"),
    _v("OIDC_CLIENT_ID", "", "OIDC"),
    _v("OIDC_CLIENT_SECRET", "", "OIDC", True),
    _v("OIDC_SCOPES", "openid email profile", "OIDC"),
    _v("OIDC_GROUPS_CLAIM", "groups", "OIDC"),
    _v("OIDC_GROUP_MAPPING", "", "OIDC"),
    _v("OIDC_BUTTON_LABEL", "Single sign-on", "OIDC"),
    _v("ENABLE_OIDC_SYNC", "0", "OIDC"),
    _v("ENABLE_LDAP_SYNC", "0", "LDAP"),
    _v("IS_LDAP_ENABLED", "0", "LDAP"),
    _v("LDAP_SERVER_URI", "", "LDAP"),
    _v("LDAP_BIND_DN", "", "LDAP"),
    _v("LDAP_BIND_PASSWORD", "", "LDAP", True),
    _v("LDAP_USER_BASE", "", "LDAP"),
    _v("LDAP_USER_FILTER", "(|(mail={login})(sAMAccountName={login})(uid={login}))", "LDAP"),
    _v("LDAP_EMAIL_ATTR", "mail", "LDAP"),
    _v("LDAP_NAME_ATTR", "cn", "LDAP"),
    _v("LDAP_GROUP_ATTR", "memberOf", "LDAP"),
    _v("LDAP_GROUP_MAPPING", "", "LDAP"),
    # SAML 2.0 (SP-initiated). SAML_GROUP_MAPPING has the same JSON shape as OIDC_GROUP_MAPPING.
    _v("IS_SAML_ENABLED", "0", "SAML"),
    _v("SAML_IDP_METADATA_URL", "", "SAML"),
    _v("SAML_IDP_METADATA_XML", "", "SAML"),
    _v("SAML_SP_ENTITY_ID", "", "SAML"),
    _v("SAML_ATTR_EMAIL", "email", "SAML"),
    _v("SAML_ATTR_NAME", "name", "SAML"),
    _v("SAML_ATTR_GROUPS", "groups", "SAML"),
    _v("SAML_GROUP_MAPPING", "", "SAML"),
    _v("SAML_BUTTON_LABEL", "Sign in with SAML", "SAML"),
    _v("ENABLE_SAML_SYNC", "0", "SAML"),
]
