# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Route table: which successful writes are recorded in the audit log.

Each rule is (methods, regex on the path, action, target_type, body fields worth keeping).
Paths are matched against request.path; named groups feed workspace slug and target id.
"""

import re

_WS = r"workspaces/(?P<slug>[^/]+)"
_PROJ = _WS + r"/projects/(?P<project_id>[0-9a-f-]{36})"
_ID = r"(?P<target_id>[0-9a-f-]{36})"

RULES = [
    # members and invitations
    (("POST",), rf"^/api/{_WS}/invitations/$", "member.invite", "workspace_invite", ("emails",)),
    (("DELETE",), rf"^/api/{_WS}/invitations/{_ID}/$", "member.invite_revoke", "workspace_invite", ()),
    (("PATCH", "PUT"), rf"^/api/{_WS}/members/{_ID}/$", "member.role_change", "workspace_member", ("role",)),
    (("DELETE",), rf"^/api/{_WS}/members/{_ID}/$", "member.remove", "workspace_member", ()),
    (("POST",), rf"^/api/{_WS}/members/leave/$", "member.leave", "workspace_member", ()),
    (("POST",), rf"^/api/{_PROJ}/members/$", "project.member_add", "project_member", ("members", "member_id", "role")),
    (("PATCH", "PUT"), rf"^/api/{_PROJ}/members/{_ID}/$", "project.member_role_change", "project_member", ("role",)),
    (("DELETE",), rf"^/api/{_PROJ}/members/{_ID}/$", "project.member_remove", "project_member", ()),
    (("POST",), rf"^/api/{_PROJ}/invitations/$", "project.invite", "project_invite", ("email", "emails")),
    # workspace and projects
    (("PATCH", "PUT"), rf"^/api/{_WS}/$", "workspace.update", "workspace", ("name", "logo", "organization_size")),
    (("DELETE",), rf"^/api/{_WS}/$", "workspace.delete", "workspace", ()),
    (("POST",), rf"^/api/{_WS}/projects/$", "project.create", "project", ("name", "identifier", "network")),
    (
        ("PATCH", "PUT"),
        rf"^/api/{_WS}/projects/{_ID}/$",
        "project.update",
        "project",
        ("name", "identifier", "network", "default_assignee", "project_lead", "archive_in", "close_in"),
    ),
    (("DELETE",), rf"^/api/{_WS}/projects/{_ID}/$", "project.delete", "project", ()),
    (("POST",), rf"^/api/{_WS}/projects/{_ID}/archive/$", "project.archive", "project", ()),
    (("DELETE",), rf"^/api/{_WS}/projects/{_ID}/archive/$", "project.unarchive", "project", ()),
    # deletes of work items
    (("DELETE",), rf"^/api/{_PROJ}/issues/{_ID}/$", "issue.delete", "issue", ()),
    # api tokens (user level, no workspace)
    (("POST",), r"^/api/users/api-tokens/$", "api_token.create", "api_token", ("label", "description", "expired_at")),
    (("DELETE",), rf"^/api/users/api-tokens/{_ID}/$", "api_token.revoke", "api_token", ()),
    # webhooks
    (("POST",), rf"^/api/{_WS}/webhooks/$", "webhook.create", "webhook", ("url", "is_active")),
    (("PATCH", "PUT"), rf"^/api/{_WS}/webhooks/{_ID}/$", "webhook.update", "webhook", ("url", "is_active")),
    (("DELETE",), rf"^/api/{_WS}/webhooks/{_ID}/$", "webhook.delete", "webhook", ()),
    # exports
    (("POST",), rf"^/api/{_WS}/export-issues/$", "export.create", "export", ("provider", "project", "multiple")),
    (("POST",), rf"^/api/{_WS}/export-analytics/$", "export.create", "export", ()),
    (("GET",), rf"^/api/{_WS}/user-activity/{_ID}/export/$", "export.user_activity", "user", ()),
    # workflow / automation / permission-like configuration (fork apps)
    (("POST", "PUT", "PATCH", "DELETE"), rf"^/api/workflows/{_PROJ}/", "workflow.change", "workflow", ()),
    (
        ("POST", "PUT", "PATCH", "DELETE"),
        rf"^/api/{_PROJ}/(auto-archive|auto-close|automations?)(/|$)",
        "automation.change",
        "automation",
        (),
    ),
]

COMPILED = [(m, re.compile(rx), a, t, f) for m, rx, a, t, f in RULES]

# Never copied into metadata, whatever a rule asks for
SECRET_FIELDS = {"password", "token", "secret", "api_key", "access_token", "refresh_token", "client_secret"}


def match(method, path):
    for methods, rx, action, target_type, fields in COMPILED:
        if method in methods:
            m = rx.match(path)
            if m:
                return action, target_type, fields, m.groupdict()
    return None
