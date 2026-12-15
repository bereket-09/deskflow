# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Invite a person to one or more boards in one step.

A board invite is the workspace invite (Guest for customers, Member for staff) plus one pending
`ProjectMemberInvite` row per board. The workspace invite is accepted through Plane's usual flow;
`apply_board_invites` then turns the pending board rows into board memberships. Nothing new is stored.
"""

import jwt
from datetime import datetime

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction

from plane.db.models import (
    Project,
    ProjectMember,
    ProjectMemberInvite,
    User,
    Workspace,
    WorkspaceMember,
    WorkspaceMemberInvite,
)

GUEST, MEMBER, ADMIN = 5, 15, 20
KIND_ROLE = {"customer": GUEST, "staff": MEMBER}


def _add_to_board(project, user, role, by=None):
    """Active membership of `user` on `project` with `role` (kept if they already have a higher one)."""
    existing = ProjectMember.all_objects.filter(project=project, member=user).first()
    if existing is None:
        ProjectMember.objects.create(
            project=project, member=user, role=role, workspace_id=project.workspace_id, created_by=by
        )
        return "added"
    if existing.deleted_at is not None:
        existing.deleted_at = None
        existing.role = role
        existing.is_active = True
        existing.save()
        return "added"
    if not existing.is_active:
        existing.is_active = True
        existing.role = role
        existing.save()
        return "added"
    return "already"


def apply_board_invites(user):
    """Give `user` the boards of their pending board invites. Call after they joined the workspace."""
    if user is None or not user.email:
        return []
    joined = []
    invites = ProjectMemberInvite.objects.filter(email__iexact=user.email, accepted=False).select_related("project")
    for invite in invites:
        wm = WorkspaceMember.objects.filter(workspace_id=invite.workspace_id, member=user, is_active=True).first()
        if wm is None or invite.project.archived_at is not None:
            continue
        _add_to_board(invite.project, user, min(invite.role, wm.role), by=invite.created_by)
        joined.append(invite.project.identifier)
        invite.delete()
    return joined


def _can_invite(user, workspace, projects):
    wm = WorkspaceMember.objects.filter(workspace=workspace, member=user, is_active=True).first()
    if wm is None:
        return False
    if wm.role >= ADMIN:
        return True
    admin_of = set(
        ProjectMember.objects.filter(
            workspace=workspace, member=user, is_active=True, role=ADMIN, project__in=projects
        ).values_list("project_id", flat=True)
    )
    return all(p.id in admin_of for p in projects)


class InviteError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def parse_request(request, slug):
    data = request.data if isinstance(request.data, dict) else {}
    raw = data.get("emails") or ([data["email"]] if data.get("email") else [])
    emails = []
    for item in raw:
        email = str(item.get("email") if isinstance(item, dict) else item).strip().lower()
        try:
            validate_email(email)
        except ValidationError:
            raise InviteError(f"Invalid email: {email}")
        if email not in emails:
            emails.append(email)
    if not emails:
        raise InviteError("An email is required")
    kind = data.get("kind", "customer")
    if kind not in KIND_ROLE:
        raise InviteError("kind must be customer or staff")
    ids = data.get("project_ids") or []
    if not isinstance(ids, list) or not ids:
        raise InviteError("Choose at least one board")
    workspace = Workspace.objects.filter(slug=slug).first()
    if workspace is None:
        raise InviteError("Workspace not found", 404)
    try:
        projects = list(Project.objects.filter(workspace=workspace, id__in=ids, archived_at__isnull=True))
    except (ValueError, ValidationError):
        raise InviteError("Unknown board")
    if len(projects) != len(set(map(str, ids))):
        raise InviteError("Unknown board")
    if not _can_invite(request.user, workspace, projects):
        raise InviteError("Only workspace admins or the board's admins can invite people to it", 403)
    return workspace, projects, emails, kind


@transaction.atomic
def invite(request, workspace, projects, emails, kind):
    """Returns one result row per email: {email, status: added|invited|already, boards, invite_id, invite_link}."""
    role = KIND_ROLE[kind]
    results = []
    for email in emails:
        user = User.objects.filter(email__iexact=email).first()
        wm = WorkspaceMember.objects.filter(workspace=workspace, member=user, is_active=True).first() if user else None
        if wm is not None:
            added = [
                p.identifier for p in projects if _add_to_board(p, user, min(role, wm.role), by=request.user) == "added"
            ]
            results.append({"email": email, "status": "added" if added else "already", "boards": added})
            continue
        wi = WorkspaceMemberInvite.objects.filter(workspace=workspace, email__iexact=email).first()
        if wi is None:
            wi = WorkspaceMemberInvite.objects.create(
                email=email,
                workspace=workspace,
                role=role,
                created_by=request.user,
                token=jwt.encode(
                    {"email": email, "timestamp": datetime.now().timestamp()}, settings.SECRET_KEY, algorithm="HS256"
                ),
            )
            fresh = True
        else:
            fresh = False
            if role < wi.role:  # never widen a pending invite
                wi.role = role
                wi.save()
        for p in projects:
            existing = ProjectMemberInvite.objects.filter(project=p, email__iexact=email, accepted=False).first()
            if existing is None:
                ProjectMemberInvite.objects.create(
                    project=p,
                    workspace=workspace,
                    email=email,
                    role=role,
                    token=wi.token,
                    created_by=request.user,
                )
        results.append(
            {
                "email": email,
                "status": "invited",
                "boards": [p.identifier for p in projects],
                "invite_id": str(wi.id),
                "fresh": fresh,
                "token": wi.token,
            }
        )
    return results


def pending(workspace, project_ids):
    """Pending invitations (people who have not joined yet) with the boards they will get."""
    rows = ProjectMemberInvite.objects.filter(
        workspace=workspace, accepted=False, project_id__in=project_ids
    ).select_related("project")
    people = {}
    for r in rows:
        e = people.setdefault(
            r.email.lower(),
            {
                "email": r.email.lower(),
                "role": r.role,
                "boards": [],
                "invited_at": r.created_at,
                "invited_by": r.created_by_id,
            },
        )
        e["boards"].append({"id": str(r.project_id), "identifier": r.project.identifier, "name": r.project.name})
        e["invited_at"] = max(e["invited_at"], r.created_at)
    for e in people.values():
        wi = WorkspaceMemberInvite.objects.filter(workspace=workspace, email__iexact=e["email"]).first()
        e["invite_id"] = str(wi.id) if wi else None
        e["invited_at"] = e["invited_at"].isoformat()
        e["kind"] = "customer" if e["role"] <= GUEST else "staff"
        e["invited_by"] = str(e["invited_by"]) if e["invited_by"] else None
    return sorted(people.values(), key=lambda x: x["email"])
