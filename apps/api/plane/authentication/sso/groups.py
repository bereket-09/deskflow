# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Map identity-provider groups to workspace roles and project memberships.

Mapping JSON (instance setting OIDC_GROUP_MAPPING / LDAP_GROUP_MAPPING):
    {"plane-admins": {"workspace": "ops", "role": 20},
     "customer-contoso": {"workspace": "ops", "role": 5, "projects": ["CTM"], "project_role": 5}}
Rules: memberships are only added or raised, never lowered, and the workspace owner is never touched. A user in
several mapped groups gets the highest role. Groups that are not in the mapping are ignored.
"""

import json
import logging

from plane.db.models import Project, ProjectMember, Workspace, WorkspaceMember

logger = logging.getLogger("plane.authentication")
VALID_ROLES = (5, 15, 20)


def parse_mapping(raw):
    if not raw:
        return {}
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        logger.warning("group mapping is not valid JSON")
        return {}
    return data if isinstance(data, dict) else {}


def desired_memberships(groups, mapping):
    """-> ({workspace_slug: role}, {(workspace_slug, project_identifier): role})"""
    ws_roles, project_roles = {}, {}
    for group in groups or []:
        rule = mapping.get(group)
        if not isinstance(rule, dict) or not rule.get("workspace"):
            continue
        slug = rule["workspace"]
        role = rule.get("role", 15)
        if role in VALID_ROLES:
            ws_roles[slug] = max(ws_roles.get(slug, 0), role)
        prole = rule.get("project_role", min(role, 15) if role in VALID_ROLES else 5)
        if prole not in VALID_ROLES:
            prole = 5
        for ident in rule.get("projects") or []:
            key = (slug, ident)
            project_roles[key] = max(project_roles.get(key, 0), prole)
    return ws_roles, project_roles


def apply_group_mapping(user, groups, raw_mapping, request=None):
    """Create/raise memberships for user. Returns a list of change descriptions."""
    mapping = parse_mapping(raw_mapping)
    ws_roles, project_roles = desired_memberships(groups, mapping)
    changes = []
    for slug, role in ws_roles.items():
        ws = Workspace.objects.filter(slug=slug).first()
        if ws is None or ws.owner_id == user.pk:
            continue
        wm = WorkspaceMember.objects.filter(workspace=ws, member=user).first()
        if wm is None:
            WorkspaceMember.objects.create(workspace=ws, member=user, role=role)
            changes.append(f"workspace {slug}: added as {role}")
        elif not wm.is_active or wm.role < role:
            wm.is_active = True
            wm.role = max(wm.role, role)
            wm.save()
            changes.append(f"workspace {slug}: set to {wm.role}")
    for (slug, ident), role in project_roles.items():
        ws = Workspace.objects.filter(slug=slug).first()
        if ws is None or not WorkspaceMember.objects.filter(workspace=ws, member=user, is_active=True).exists():
            continue
        project = Project.objects.filter(workspace=ws, identifier=ident).first()
        if project is None:
            continue
        pm = ProjectMember.objects.filter(project=project, member=user).first()
        if pm is None:
            ProjectMember.objects.create(project=project, member=user, role=role, workspace=ws)
            changes.append(f"project {ident}: added as {role}")
        elif not pm.is_active or pm.role < role:
            pm.is_active = True
            pm.role = max(pm.role, role)
            pm.save()
            changes.append(f"project {ident}: set to {pm.role}")
    if changes and request is not None:
        try:
            from plane.audit.services import record

            record(request, "sso.group_sync", user=user, target_type="user", target_id=user.pk,
                   metadata={"changes": changes, "groups": list(groups or [])[:50]})
        except Exception:  # noqa: BLE001
            logger.exception("audit of group sync failed")
    return changes
