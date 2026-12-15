# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from plane.authentication.session import BaseSessionAuthentication
from plane.db.models import Project, ProjectMember, Workspace, WorkspaceMember
from plane.roles import services
from plane.roles.catalog import (
    ADMIN,
    BUILTIN,
    BUILTIN_NAMES,
    FIELD_KEYS,
    FIELD_MODES,
    FIELDS,
    GUEST,
    KEYS,
    MEMBER,
    PERMISSIONS,
)
from plane.roles.models import BuiltinRoleRules, ItemRestriction, Role, RoleAssignment


def _err(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({"error": message}, status=code)


def _role_payload(role, count=None):
    return {
        "id": str(role.id),
        "name": role.name,
        "description": role.description,
        "base_role": role.base_role,
        "permissions": [k for k in KEYS if k in role.permissions],
        "field_rules": {k: v for k, v in (role.field_rules or {}).items() if k in FIELD_KEYS and v in FIELD_MODES},
        "member_count": count if count is not None else RoleAssignment.objects.filter(role=role).count(),
    }


class BaseRolesView(APIView):
    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def workspace(self, slug, min_role=MEMBER):
        workspace = Workspace.objects.filter(slug=slug).first()
        wm = (
            WorkspaceMember.objects.filter(workspace=workspace, member=self.request.user, is_active=True).first()
            if workspace
            else None
        )
        if wm is None or wm.role < min_role:
            return None, None
        return workspace, wm


def _builtin_rules(workspace):
    """{"15": {field: mode}, "5": {...}}: field rules of the built-in Member and Guest roles."""
    rows = {r.base_role: r.field_rules for r in BuiltinRoleRules.objects.filter(workspace=workspace)}
    return {
        str(role): {k: v for k, v in (rows.get(role) or {}).items() if k in FIELD_KEYS and v in FIELD_MODES}
        for role in (MEMBER, GUEST)
    }


class BuiltinFieldRulesView(BaseRolesView):
    """Field rules (read-only / hidden) for the built-in Member and Guest roles, workspace wide.
    GET: anyone in the workspace. PUT {"base_role": 15, "field_rules": {...}}: workspace admins."""

    def get(self, request, slug):
        workspace, _ = self.workspace(slug)
        if workspace is None:
            return _err("Not found", status.HTTP_404_NOT_FOUND)
        return Response(_builtin_rules(workspace))

    def put(self, request, slug):
        workspace, _ = self.workspace(slug, ADMIN)
        if workspace is None:
            return _err("Only workspace admins can manage roles.", status.HTTP_403_FORBIDDEN)
        base_role = request.data.get("base_role")
        if base_role not in (MEMBER, GUEST):
            return _err("The built-in roles with field rules are Member and Guest.")
        data, error = _clean({"field_rules": request.data.get("field_rules") or {}}, partial=True)
        if error:
            return _err(error)
        row = BuiltinRoleRules.objects.filter(workspace=workspace, base_role=base_role).first()
        if row is None:
            row = BuiltinRoleRules(workspace=workspace, base_role=base_role, created_by=request.user)
        row.field_rules = data.get("field_rules", {})
        row.save()
        return Response(_builtin_rules(workspace))


class RolesView(BaseRolesView):
    """GET: the permission catalog, built-in roles and custom roles. POST (workspace admin): create a role."""

    def get(self, request, slug):
        workspace, _ = self.workspace(slug)
        if workspace is None:
            return _err("Not found", status.HTTP_404_NOT_FOUND)
        counts = {}
        for row in RoleAssignment.objects.filter(workspace=workspace).values_list("role_id", flat=True):
            counts[row] = counts.get(row, 0) + 1
        return Response(
            {
                "permissions": [
                    {"key": k, "label": label, "description": desc, "enforced": enforced}
                    for k, label, desc, enforced in PERMISSIONS
                ],
                "fields": [{"key": k, "label": label} for k, label, _ in FIELDS],
                "builtin": [
                    {"base_role": r, "name": BUILTIN_NAMES[r], "permissions": [k for k in KEYS if k in BUILTIN[r]]}
                    for r in (ADMIN, MEMBER, GUEST)
                ],
                "roles": [_role_payload(r, counts.get(r.id, 0)) for r in Role.objects.filter(workspace=workspace)],
                "builtin_field_rules": _builtin_rules(workspace),
            }
        )

    def post(self, request, slug):
        workspace, _ = self.workspace(slug, ADMIN)
        if workspace is None:
            return _err("Only workspace admins can manage roles.", status.HTTP_403_FORBIDDEN)
        data, error = _clean(request.data)
        if error:
            return _err(error)
        try:
            with transaction.atomic():
                role = Role.objects.create(workspace=workspace, created_by=request.user, **data)
        except IntegrityError:
            return _err("A role with this name already exists.")
        return Response(_role_payload(role), status=status.HTTP_201_CREATED)


def _clean(data, partial=False):
    out = {}
    if "name" in data or not partial:
        name = str(data.get("name") or "").strip()
        if not name:
            return None, "A role needs a name."
        if name.lower() in {n.lower() for n in BUILTIN_NAMES.values()}:
            return None, "That name is used by a built-in role."
        out["name"] = name[:80]
    if "description" in data:
        out["description"] = str(data.get("description") or "")[:300]
    if "base_role" in data:
        if data["base_role"] not in (MEMBER, GUEST):
            return None, "The base role is Member or Guest."
        out["base_role"] = data["base_role"]
    if "permissions" in data or not partial:
        perms = data.get("permissions") or []
        if not isinstance(perms, list) or any(p not in KEYS for p in perms):
            return None, "Unknown permission."
        out["permissions"] = [k for k in KEYS if k in perms]
    if "field_rules" in data:
        rules = data.get("field_rules") or {}
        if not isinstance(rules, dict) or any(k not in FIELD_KEYS or v not in FIELD_MODES for k, v in rules.items()):
            return None, "Unknown field or mode. A field is read-only or hidden."
        out["field_rules"] = {k: rules[k] for k in FIELD_KEYS if k in rules}
    return out, None


class RoleDetailView(BaseRolesView):
    def _role(self, slug, pk, min_role):
        workspace, _ = self.workspace(slug, min_role)
        if workspace is None:
            return None
        return Role.objects.filter(workspace=workspace, pk=pk).first()

    def get(self, request, slug, pk):
        role = self._role(slug, pk, MEMBER)
        if role is None:
            return _err("Not found", status.HTTP_404_NOT_FOUND)
        rows = (
            RoleAssignment.objects.filter(role=role)
            .select_related("member", "project")
            .order_by("project__name", "member__display_name")
        )
        payload = _role_payload(role)
        payload["members"] = [
            {
                "user_id": str(a.member_id),
                "display_name": a.member.display_name,
                "email": a.member.email,
                "project_id": str(a.project_id),
                "project_name": a.project.name,
                "project_identifier": a.project.identifier,
            }
            for a in rows
        ]
        return Response(payload)

    def patch(self, request, slug, pk):
        role = self._role(slug, pk, ADMIN)
        if role is None:
            return _err("Not found", status.HTTP_404_NOT_FOUND)
        data, error = _clean(request.data, partial=True)
        if error:
            return _err(error)
        if "base_role" in data and data["base_role"] != role.base_role and RoleAssignment.objects.filter(role=role).exists():
            return _err("Remove the role from its members before changing the base role.")
        for key, value in data.items():
            setattr(role, key, value)
        role.updated_by = request.user
        try:
            with transaction.atomic():
                role.save()
        except IntegrityError:
            return _err("A role with this name already exists.")
        return Response(_role_payload(role))

    def delete(self, request, slug, pk):
        role = self._role(slug, pk, ADMIN)
        if role is None:
            return _err("Not found", status.HTTP_404_NOT_FOUND)
        # holders fall back to their normal Plane role
        for a in RoleAssignment.objects.filter(role=role):
            a.delete()
        role.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ProjectRolesBase(BaseRolesView):
    def project(self, slug, project_id, need_admin=False):
        workspace, wm = self.workspace(slug)
        if workspace is None:
            return None
        project = Project.objects.filter(pk=project_id, workspace=workspace).first()
        if project is None:
            return None
        pm = ProjectMember.objects.filter(project=project, member=self.request.user, is_active=True).first()
        if need_admin:
            if wm.role < ADMIN and not (pm and pm.role == ADMIN):
                return None
        elif pm is None and wm.role < ADMIN:
            return None
        return project


class ProjectAssignmentsView(ProjectRolesBase):
    """GET: who holds which custom role in this project, as {user_id: role}."""

    def get(self, request, slug, project_id):
        project = self.project(slug, project_id)
        if project is None:
            return _err("Not found", status.HTTP_404_NOT_FOUND)
        rows = RoleAssignment.objects.filter(project=project).select_related("role")
        return Response({str(a.member_id): {"id": str(a.role_id), "name": a.role.name} for a in rows})


class ProjectMemberRoleView(ProjectRolesBase):
    """PUT {role_id}: give a project member a custom role; {role_id: null} takes it away."""

    def put(self, request, slug, project_id, user_id):
        project = self.project(slug, project_id, need_admin=True)
        if project is None:
            return _err("Only project or workspace admins can change roles.", status.HTTP_403_FORBIDDEN)
        pm = ProjectMember.objects.filter(project=project, member_id=user_id, is_active=True).first()
        if pm is None:
            return _err("Not a member of this project.", status.HTTP_404_NOT_FOUND)
        role_id = request.data.get("role_id")
        with transaction.atomic():
            for a in RoleAssignment.objects.filter(project=project, member_id=user_id):
                a.delete()
            if role_id:
                role = Role.objects.filter(pk=role_id, workspace=project.workspace).first()
                if role is None:
                    return _err("Unknown role.")
                if pm.role == ADMIN:
                    return _err("This person is a project admin. Make them a Member first, then give them the role.")
                wm = WorkspaceMember.objects.filter(workspace=project.workspace, member_id=user_id, is_active=True).first()
                if wm is None or wm.role < role.base_role:
                    return _err("Their workspace role is lower than this role's base role.")
                if pm.role != role.base_role:
                    pm.role = role.base_role
                    pm.save(update_fields=["role"])
                RoleAssignment.objects.create(project=project, member_id=user_id, role=role, created_by=request.user)
        return Response({"role_id": str(role_id) if role_id else None})


class MyPermissionsView(BaseRolesView):
    """What the signed-in user may do in a project, for hiding buttons in the web app."""

    def get(self, request, slug, project_id):
        workspace, _ = self.workspace(slug, GUEST)
        if workspace is None or not Project.objects.filter(pk=project_id, workspace=workspace).exists():
            return _err("Not found", status.HTTP_404_NOT_FOUND)
        label = services.role_label(request.user, project_id)
        if label is None:
            return _err("Not found", status.HTTP_404_NOT_FOUND)
        perms = services.permissions_for(request.user, project_id)
        return Response(
            {
                "role": label,
                "permissions": [k for k in KEYS if k in perms],
                "fields": services.field_rules(request.user, project_id),
            }
        )


class ItemRestrictionView(BaseRolesView):
    """The Restricted setting of one work item.

    GET (anyone who can see the item): who it is restricted to. PUT {users: [ids], roles: [ids]} restricts it (or
    changes the list). DELETE lifts the restriction. Changing it needs a project or workspace admin, or the creator."""

    def _load(self, request, slug, project_id, issue_id):
        from plane.db.models import Issue

        workspace, wm = self.workspace(slug, GUEST)
        if workspace is None:
            return None, None, None
        # Issue.objects already hides the item from people who may not see it
        issue = Issue.objects.filter(pk=issue_id, project_id=project_id, workspace=workspace).first()
        if issue is None:
            return None, None, None
        pm = ProjectMember.objects.filter(project_id=project_id, member=request.user, is_active=True).first()
        can_edit = (
            wm.role >= ADMIN or (pm is not None and pm.role >= ADMIN) or issue.created_by_id == request.user.id
        )
        return workspace, issue, can_edit

    def _payload(self, issue, can_edit):
        row = ItemRestriction.objects.filter(issue=issue).first()
        users = list(row.allowed_users) if row else []
        roles = list(row.allowed_roles) if row else []
        from plane.db.models import User

        return {
            "restricted": row is not None,
            "allow_involved": row.allow_involved if row else True,
            "can_edit": bool(can_edit),
            "users": [
                {"id": str(u.id), "display_name": u.display_name}
                for u in User.objects.filter(pk__in=users).order_by("display_name")
            ],
            "roles": [{"id": str(r.id), "name": r.name} for r in Role.objects.filter(pk__in=roles)],
        }

    def get(self, request, slug, project_id, issue_id):
        _, issue, can_edit = self._load(request, slug, project_id, issue_id)
        if issue is None:
            return _err("Not found", status.HTTP_404_NOT_FOUND)
        return Response(self._payload(issue, can_edit))

    def put(self, request, slug, project_id, issue_id):
        workspace, issue, can_edit = self._load(request, slug, project_id, issue_id)
        if issue is None:
            return _err("Not found", status.HTTP_404_NOT_FOUND)
        if not can_edit:
            return _err("Only project admins or the creator can restrict this item.", status.HTTP_403_FORBIDDEN)
        users = request.data.get("users") or []
        roles = request.data.get("roles") or []
        if not isinstance(users, list) or not isinstance(roles, list):
            return _err("users and roles are lists of ids.")
        try:
            members = {
                str(i)
                for i in ProjectMember.objects.filter(
                    project_id=project_id, is_active=True, member_id__in=users
                ).values_list("member_id", flat=True)
            }
            valid_roles = {
                str(i) for i in Role.objects.filter(workspace=workspace, pk__in=roles).values_list("pk", flat=True)
            }
        except (ValueError, TypeError):
            return _err("users and roles are lists of ids.")
        if {str(u) for u in users} - members:
            return _err("Only people on this board can be added.")
        if {str(r) for r in roles} - valid_roles:
            return _err("Unknown role.")
        involved = request.data.get("allow_involved")
        if involved is not None and not isinstance(involved, bool):
            return _err("allow_involved is true or false.")
        row = ItemRestriction.objects.filter(issue=issue).first()
        if row is None:
            row = ItemRestriction(issue=issue, project_id=project_id, workspace=workspace, created_by=request.user)
        if involved is not None:
            row.allow_involved = involved
        # Whoever restricts the item keeps access, even when assignees and the reporter no longer do
        if not row.allow_involved:
            members.add(str(request.user.id))
        row.allowed_users = sorted(members)
        row.allowed_roles = sorted(valid_roles)
        row.save()
        return Response(self._payload(issue, can_edit))

    def delete(self, request, slug, project_id, issue_id):
        _, issue, can_edit = self._load(request, slug, project_id, issue_id)
        if issue is None:
            return _err("Not found", status.HTTP_404_NOT_FOUND)
        if not can_edit:
            return _err("Only project admins or the creator can lift the restriction.", status.HTTP_403_FORBIDDEN)
        ItemRestriction.objects.filter(issue=issue).delete()
        # Live clients were told nothing while it was restricted; tell them the item is there now
        from plane.realtime.publisher import publish_now

        publish_now("issue.updated", project_id, issue.pk, request.user.id)
        return Response(self._payload(issue, can_edit))
