# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""LDAP / Active Directory sign-in with group sync.

Needs the optional ldap3 package (see pyproject optional-dependencies "sso"). When it is not installed the
feature reports itself unavailable and the sign-in endpoint answers LDAP_NOT_CONFIGURED; nothing else is affected.
Flow: bind with the service account, search the user by LDAP_USER_FILTER, re-bind as the found DN with the typed
password, read e-mail / name / group attribute, then reuse the shared account creation and group mapping.
"""

import os

from plane.authentication.adapter.base import Adapter
from plane.authentication.adapter.error import AUTHENTICATION_ERROR_CODES, AuthenticationException
from plane.license.utils.instance_value import get_configuration_value

from .groups import apply_group_mapping

KEYS = ["IS_LDAP_ENABLED", "LDAP_SERVER_URI", "LDAP_BIND_DN", "LDAP_BIND_PASSWORD", "LDAP_USER_BASE",
        "LDAP_USER_FILTER", "LDAP_EMAIL_ATTR", "LDAP_NAME_ATTR", "LDAP_GROUP_ATTR", "LDAP_GROUP_MAPPING"]
DEFAULTS = {"IS_LDAP_ENABLED": "0", "LDAP_EMAIL_ATTR": "mail", "LDAP_NAME_ATTR": "cn", "LDAP_GROUP_ATTR": "memberOf",
            "LDAP_USER_FILTER": "(|(mail={login})(sAMAccountName={login})(uid={login}))"}


def ldap3_available():
    try:
        import ldap3  # noqa: F401

        return True
    except ImportError:
        return False


def get_ldap_config():
    vals = get_configuration_value([{"key": k, "default": os.environ.get(k, DEFAULTS.get(k, ""))} for k in KEYS])
    return dict(zip(KEYS, vals))


def _err(code):
    return AuthenticationException(error_code=AUTHENTICATION_ERROR_CODES[code], error_message=code)


def escape_filter_value(value):
    from ldap3.utils.conv import escape_filter_chars

    return escape_filter_chars(value)


def cn_of(dn):
    """'CN=plane-admins,OU=Groups,DC=x' -> 'plane-admins' so mappings can use short names."""
    first = str(dn).split(",")[0]
    return first.split("=", 1)[1] if "=" in first else str(dn)


class LDAPProvider(Adapter):
    provider = "ldap"

    def __init__(self, request, login, password, callback=None):
        super().__init__(request=request, provider=self.provider, callback=callback)
        self.cfg = get_ldap_config()
        if not (ldap3_available() and self.cfg["IS_LDAP_ENABLED"] == "1" and self.cfg["LDAP_SERVER_URI"]
                and self.cfg["LDAP_USER_BASE"]):
            raise _err("LDAP_NOT_CONFIGURED")
        self.login, self.password = login, password
        self.groups = []

    def authenticate(self):
        import ldap3

        if not self.login or not self.password:  # empty password would be an anonymous bind
            raise _err("LDAP_AUTHENTICATION_FAILED")
        cfg = self.cfg
        server = ldap3.Server(cfg["LDAP_SERVER_URI"], get_info=ldap3.NONE, connect_timeout=10)
        try:
            svc = ldap3.Connection(server, user=cfg["LDAP_BIND_DN"] or None, password=cfg["LDAP_BIND_PASSWORD"] or None,
                                   auto_bind=True, receive_timeout=15)
            flt = cfg["LDAP_USER_FILTER"].replace("{login}", escape_filter_value(self.login))
            attrs = [cfg["LDAP_EMAIL_ATTR"], cfg["LDAP_NAME_ATTR"], cfg["LDAP_GROUP_ATTR"]]
            svc.search(cfg["LDAP_USER_BASE"], flt, attributes=attrs, size_limit=2)
            entries = list(svc.entries)
            svc.unbind()
            if len(entries) != 1:
                raise _err("LDAP_AUTHENTICATION_FAILED")
            entry = entries[0]
            user_conn = ldap3.Connection(server, user=entry.entry_dn, password=self.password, auto_bind=True,
                                         receive_timeout=15)
            user_conn.unbind()
        except ldap3.core.exceptions.LDAPException:
            self.logger.warning("LDAP authentication failed")
            raise _err("LDAP_AUTHENTICATION_FAILED")

        def attr(name):
            v = entry[name].value if name in entry.entry_attributes else None
            return v[0] if isinstance(v, list) and v else v

        email = attr(cfg["LDAP_EMAIL_ATTR"])
        raw_groups = entry[cfg["LDAP_GROUP_ATTR"]].values if cfg["LDAP_GROUP_ATTR"] in entry.entry_attributes else []
        self.groups = [g for dn in raw_groups for g in (str(dn), cn_of(dn))]
        name = str(attr(cfg["LDAP_NAME_ATTR"]) or "")
        self.user_data = {
            "email": email,
            "user": {"provider_id": str(entry.entry_dn), "email": email, "avatar": "",
                     "first_name": name.split(" ")[0], "last_name": " ".join(name.split(" ")[1:]),
                     "is_password_autoset": True},
        }
        user = self.complete_login_or_signup()
        apply_group_mapping(user, self.groups, cfg["LDAP_GROUP_MAPPING"], request=self.request)
        return user
