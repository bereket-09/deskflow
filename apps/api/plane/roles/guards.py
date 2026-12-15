# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Request-level guards for granular access control, shared by the web API (middleware) and the external /api/v1
API (BaseAPIView.initial), so both enforce the same rules:

- a URL that carries an `issue_id` answers 404 for a restricted item the person may not see;
- a write to a work item endpoint (create, update, bulk dates, intake, drafts) that sets a field the person's role
  holds read-only or hidden answers 403;
- list requests may not group, sort or filter by a field hidden from the person's role (that would leak its values).
"""

import re

from rest_framework.exceptions import NotFound, PermissionDenied

from plane.roles.restrictions import can_see

# URL segments of the endpoints that create or change work items
WORK_ITEM_PATH = re.compile(
    r"/(issues|work-items|intake-issues|inbox-issues|draft-issues|draft-to-issue|issue-dates|issue-relation|sub-issues)(/|$)"
)
WRITE_METHODS = ("POST", "PUT", "PATCH")

# query parameters that expose a field's values (grouping, sorting, filtering), per field rule key
FIELD_QUERY_PARAMS = {
    "priority": {"priority"},
    "story_points": {"estimate_point", "point", "estimate_point__key"},
    "dates": {"start_date", "target_date"},
    "assignees": {"assignees", "assignee_id", "assignee_ids", "assignees__first_name"},
    "labels": {"labels", "label_id", "label_ids", "labels__name"},
}


def _dicts(body):
    """The body plus the dicts nested one level in it ({"issue": {...}}, {"updates": [{...}]}, a bare list)."""
    out = []
    if isinstance(body, dict):
        out.append(body)
        for value in body.values():
            if isinstance(value, dict):
                out.append(value)
            elif isinstance(value, list):
                out.extend(v for v in value if isinstance(v, dict))
    elif isinstance(body, list):
        out.extend(v for v in body if isinstance(v, dict))
    return out


def check_restricted_item(user, view_kwargs):
    issue_id = view_kwargs.get("issue_id")
    if issue_id is None or user is None or not user.is_authenticated:
        return
    from plane.roles.models import ItemRestriction

    if ItemRestriction.objects.filter(issue_id=issue_id).exists() and not can_see(user, issue_id):
        raise NotFound("Work item not found")


def check_field_writes(user, method, path, view_kwargs, body):
    if method not in WRITE_METHODS or not WORK_ITEM_PATH.search(path) or user is None or not user.is_authenticated:
        return
    from plane.roles import services

    for data in _dicts(body):
        project_id = view_kwargs.get("project_id") or data.get("project_id")
        if not project_id:
            continue
        services.guard_item_fields(user, project_id, data, creating=method == "POST")


def strip_hidden_field_params(user, method, view_kwargs, params):
    """A copy of the query string without grouping/sorting/filtering by a hidden field (None when unchanged)."""
    project_id = view_kwargs.get("project_id")
    if method != "GET" or not project_id or user is None or not user.is_authenticated:
        return None
    from plane.roles import services

    hidden = set()
    for field, mode in services.field_rules(user, project_id).items():
        if mode == "hidden":
            hidden |= FIELD_QUERY_PARAMS.get(field, set())
    if not hidden:
        return None
    clean = params.copy()
    changed = False
    for key in list(clean.keys()):
        if key in hidden:
            del clean[key]
            changed = True
    for key in ("group_by", "sub_group_by", "order_by"):
        if clean.get(key, "").lstrip("-") in hidden:
            del clean[key]
            changed = True
    return clean if changed else None
