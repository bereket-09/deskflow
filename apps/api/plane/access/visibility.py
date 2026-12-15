# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Who may see whom: customers (workspace guests) only see the people on their own boards."""

from plane.db.models import ProjectMember, WorkspaceMember

GUEST = 5


def is_workspace_guest(user, slug):
    return WorkspaceMember.objects.filter(workspace__slug=slug, member=user, is_active=True, role__lte=GUEST).exists()


def peer_user_ids(user, slug):
    """Ids of the people sharing at least one active board with `user` (the user included)."""
    project_ids = ProjectMember.objects.filter(
        workspace__slug=slug, member=user, is_active=True, project__archived_at__isnull=True
    ).values("project_id")
    ids = set(
        ProjectMember.objects.filter(workspace__slug=slug, project_id__in=project_ids, is_active=True).values_list(
            "member_id", flat=True
        )
    )
    ids.add(user.id)
    return ids


def guest_comment_filter(user, project_id):
    """Q limiting comments to what a customer may read, or None for staff.

    A guest on the board reads the public (EXTERNAL) comments and their own, never the internal notes."""
    from django.db.models import Q

    from plane.roles import services as custom_roles

    _, custom = custom_roles.project_role(user, project_id)
    if custom is not None:
        # A custom role decides by itself whether internal notes are visible
        if "see_internal_comments" in custom.permissions:
            return None
        return Q(access="EXTERNAL") | Q(actor=user) | Q(created_by=user)
    if ProjectMember.objects.filter(project_id=project_id, member=user, is_active=True, role=GUEST).exists():
        return Q(access="EXTERNAL") | Q(actor=user) | Q(created_by=user)
    return None
