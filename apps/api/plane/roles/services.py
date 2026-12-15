# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Permission check helper used by the API views.

    from plane.roles import services as roles
    roles.require(request.user, project_id, "manage_sprints")

Without a custom role the answer is the built-in one for the person's Plane role. A custom role only counts
while the person still has the role's base role in the project, so changing someone to Admin or Guest in the
normal members settings switches the custom role off by itself.
"""

from rest_framework.exceptions import PermissionDenied

from plane.db.models import ProjectMember
from plane.roles.catalog import ADMIN, BUILTIN, BUILTIN_NAMES, KEYS
from plane.roles.models import RoleAssignment


def project_role(user, project_id):
    """(ProjectMember, Role or None) for an active member; (None, None) otherwise."""
    member = ProjectMember.objects.filter(member=user, project_id=project_id, is_active=True).first()
    if member is None:
        return None, None
    assignment = (
        RoleAssignment.objects.filter(member=user, project_id=project_id).select_related("role").first()
    )
    if assignment and assignment.role.base_role == member.role and member.role < ADMIN:
        return member, assignment.role
    return member, None


def permissions_for(user, project_id):
    member, role = project_role(user, project_id)
    if member is None:
        return set()
    if role is not None:
        return {k for k in role.permissions if k in KEYS}
    return set(BUILTIN.get(member.role, set()))


def can(user, project_id, permission):
    return permission in permissions_for(user, project_id)


def require(user, project_id, permission, message=None):
    if not can(user, project_id, permission):
        raise PermissionDenied(message or "Your role does not allow this.")


def role_label(user, project_id):
    member, role = project_role(user, project_id)
    if member is None:
        return None
    if role is not None:
        return {"id": str(role.id), "name": role.name, "builtin": False}
    return {"id": None, "name": BUILTIN_NAMES.get(member.role, "Member"), "builtin": True}


# --- Helpers that can only ever refuse or grant extra to people who hold a custom role. -------------------------
# People on a built-in role (Admin, Member, Guest) are never touched by these, so nothing changes for them.

def holds_custom(user, project_id, permission):
    """True when the person holds a custom role in the project that grants `permission`."""
    _, role = project_role(user, project_id)
    return role is not None and permission in role.permissions


def deny_custom(user, project_id, permission, message=None):
    """403 only when the person holds a custom role that does NOT grant `permission`."""
    _, role = project_role(user, project_id)
    if role is not None and permission not in role.permissions:
        raise PermissionDenied(message or "Your role does not allow this.")


def lacks_custom(user, project_id, permission):
    _, role = project_role(user, project_id)
    return role is not None and permission not in role.permissions


def require_edit_items(user, project_id, issue_ids, message=None):
    """A custom role without edit_any_item may only touch items it is assigned to or created."""
    _, role = project_role(user, project_id)
    if role is None or "edit_any_item" in role.permissions:
        return
    from django.db.models import Q

    from plane.db.models import Issue

    ids = {str(i) for i in issue_ids}
    own = set(
        str(pk)
        for pk in Issue.objects.filter(Q(assignees=user) | Q(created_by=user), pk__in=ids, project_id=project_id)
        .values_list("pk", flat=True)
    )
    if ids - own:
        raise PermissionDenied(message or "Your role only lets you change items assigned to or created by you.")


# --- Restricted fields (per custom role) --------------------------------------------------------------------------
# Custom roles carry their own field_rules; Member and Guest follow the workspace's built-in role rules; Admins never.

def field_rules(user, project_id):
    """{field_key: "readonly" | "hidden"} for the person in this project.

    A custom role's own rules apply to its holders; everyone else on the built-in Member or Guest role gets the
    workspace-level rules set for that built-in role (Roles page); Admins are never restricted."""
    from plane.roles.catalog import FIELD_KEYS, FIELD_MODES
    from plane.roles.models import BuiltinRoleRules

    member, role = project_role(user, project_id)
    if member is None:
        return {}
    if role is not None:
        rules = role.field_rules
    elif member.role < ADMIN:
        row = BuiltinRoleRules.objects.filter(workspace_id=member.workspace_id, base_role=member.role).first()
        rules = row.field_rules if row else {}
    else:
        return {}
    return {k: v for k, v in (rules or {}).items() if k in FIELD_KEYS and v in FIELD_MODES}


def field_mode(user, project_id, field):
    return field_rules(user, project_id).get(field)


def require_field(user, project_id, field, action="change"):
    """403 with a clear message when the person's role may not change `field` (readonly or hidden)."""
    from plane.roles.catalog import FIELDS

    mode = field_mode(user, project_id, field)
    if mode:
        label = next((f[1] for f in FIELDS if f[0] == field), field)
        raise PermissionDenied(f'Your role cannot {action} "{label}": it is {"read-only" if mode == "readonly" else "hidden"} for you.')


def guard_item_fields(user, project_id, data, creating=False):
    """Reject a work item write that touches a field the person's role may not change.

    On update any listed key counts. On create only a non-empty value counts (defaults are fine)."""
    from plane.roles.catalog import FIELD_API_KEYS, FIELDS

    rules = field_rules(user, project_id)
    if not rules:
        return
    for key, mode in rules.items():
        for api_key in FIELD_API_KEYS.get(key, ()):
            if api_key not in data:
                continue
            value = data.get(api_key)
            if creating and (value in (None, "", [], "none")):
                continue
            label = next((f[1] for f in FIELDS if f[0] == key), key)
            raise PermissionDenied(
                f'"{label}" is {"read-only" if mode == "readonly" else "hidden"} for your role, so it cannot be changed.'
            )


def hidden_api_keys(user, project_id):
    """Work item API keys to leave out of responses for this person in this project."""
    from plane.roles.catalog import FIELD_API_KEYS

    keys = set()
    for field, mode in field_rules(user, project_id).items():
        if mode == "hidden":
            keys.update(FIELD_API_KEYS.get(field, ()))
    return keys


# JQL field name -> restricted-field key. A query that filters or sorts on a field hidden for the person would reveal
# its values through which items match, so items on boards where that field is hidden are left out of the results.
JQL_FIELD_KEYS = {"priority": "priority", "due": "dates", "assignee": "assignees", "labels": "labels"}


def _jql_fields(node, found):
    from dataclasses import fields as dc_fields, is_dataclass

    if isinstance(node, (list, tuple)):
        for item in node:
            _jql_fields(item, found)
        return
    if not is_dataclass(node):
        return
    canonical = getattr(node, "canonical_field", None)
    if canonical:
        found.add(canonical)
    for f in dc_fields(node):
        _jql_fields(getattr(node, f.name), found)


def exclude_hidden_jql_fields(compiled, user):
    """Drop items on boards where a field the query uses is hidden for this person."""
    from plane.roles.middleware import _any_field_rules

    if not _any_field_rules():
        return compiled.queryset
    used = set()
    _jql_fields(compiled.ast, used)
    _jql_fields(compiled.order_by, used)
    keys = {JQL_FIELD_KEYS[f] for f in used if f in JQL_FIELD_KEYS}
    if not keys:
        return compiled.queryset
    blocked = [
        pid
        for pid in compiled.visible_project_ids
        if any(field_rules(user, pid).get(k) == "hidden" for k in keys)
    ]
    return compiled.queryset.exclude(project_id__in=blocked) if blocked else compiled.queryset
