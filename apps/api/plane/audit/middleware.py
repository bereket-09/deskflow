# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import json
from urllib.parse import parse_qs, urlparse

from .rules import SECRET_FIELDS, match
from .services import record

WRITE = {"POST", "PUT", "PATCH", "DELETE"}
AUTH_FAIL_PATHS = ("/auth/sign-in/", "/auth/magic-sign-in/", "/auth/spaces/sign-in/", "/auth/oidc/callback/",
                   "/auth/ldap/sign-in/", "/auth/saml/acs/")
MAX_BODY = 20_000


def _body_fields(request, fields):
    if not fields or request.method == "GET":
        return {}
    try:
        raw = request.body
        if not raw or len(raw) > MAX_BODY:
            return {}
        data = json.loads(raw)
    except Exception:  # noqa: BLE001
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: data[k] for k in fields if k in data and k not in SECRET_FIELDS}


class AuditMiddleware:
    """Records successful writes on audited routes and failed sign-ins.

    Sign-in / sign-out success comes from Django's auth signals (see signals.py).
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        rule = None
        if request.path.startswith("/api/") and (request.method in WRITE or request.method == "GET"):
            rule = match(request.method, request.path)
        body = _body_fields(request, rule[2]) if rule and request.method in WRITE else {}
        response = self.get_response(request)
        try:
            if rule and response.status_code < 400:
                self._record_rule(request, response, rule, body)
            elif request.method == "POST" and request.path in AUTH_FAIL_PATHS:
                self._record_auth_failure(request, response)
        except Exception:  # noqa: BLE001
            pass
        return response

    def _record_rule(self, request, response, rule, body):
        action, target_type, _fields, groups = rule
        workspace = None
        slug = groups.get("slug")
        if slug:
            from plane.db.models import Workspace

            workspace = Workspace.objects.filter(slug=slug).first()
        meta = dict(body)
        if groups.get("project_id"):
            meta["project_id"] = groups["project_id"]
        record(request, action, workspace=workspace, target_type=target_type, target_id=groups.get("target_id", ""),
               metadata=meta, status_code=response.status_code)

    def _record_auth_failure(self, request, response):
        location = response.headers.get("Location", "") if response.status_code in (301, 302, 303) else ""
        if "error_code" not in parse_qs(urlparse(location).query):
            return
        meta = {"error_code": parse_qs(urlparse(location).query).get("error_code", [""])[0]}
        record(request, "auth.sign_in_failed", target_type="user", metadata=meta,
               actor_email=(request.POST.get("email") or "")[:255], status_code=response.status_code)
