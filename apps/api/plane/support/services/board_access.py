# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Which customer people may open which boards.

A customer's people (contacts who accepted their portal invite) become Guests on a board when the board is
linked to that customer and to no other, and it is not a support desk (desk boards are shared queues; customers
see their own tickets there through the portal). Nobody else's people are ever added. Staff are never touched.
"""

from django.db.models import Count

from plane.db.models import Project, ProjectMember, WorkspaceMember
from plane.support.models import CustomerBoard, CustomerContact, SupportDesk

GUEST = 5


def board_owner(project):
    """The one customer whose own board this is, or None (no link, several customers, or a support desk)."""
    if SupportDesk.objects.filter(project=project).exists():
        return None
    links = list(CustomerBoard.objects.filter(project=project).values_list("customer_id", flat=True).distinct())
    return links[0] if len(links) == 1 else None


def owners_by_identifier(workspace):
    """Board identifier -> customer id, for boards owned by exactly one customer."""
    rows = (
        CustomerBoard.objects.filter(customer__workspace=workspace)
        .values("project__identifier")
        .annotate(n=Count("customer", distinct=True))
    )
    single = {r["project__identifier"] for r in rows if r["n"] == 1}
    desks = set(SupportDesk.objects.filter(workspace=workspace).values_list("project__identifier", flat=True))
    return {
        b.project.identifier: b.customer_id
        for b in CustomerBoard.objects.filter(customer__workspace=workspace).select_related("project")
        if b.project.identifier in single and b.project.identifier not in desks
    }


def _is_staff(workspace, user):
    wm = WorkspaceMember.objects.filter(workspace=workspace, member=user, is_active=True).first()
    return wm is not None and wm.role > GUEST


def _add_guest(project, user):
    workspace = project.workspace
    wm = WorkspaceMember.all_objects.filter(workspace=workspace, member=user).first()
    if wm is None:
        WorkspaceMember.objects.create(workspace=workspace, member=user, role=GUEST)
    elif wm.deleted_at is not None or not wm.is_active:
        wm.deleted_at, wm.is_active, wm.role = None, True, GUEST
        wm.save()
    pm = ProjectMember.all_objects.filter(project=project, member=user).first()
    if pm is None:
        ProjectMember.objects.create(project=project, member=user, role=GUEST, workspace=workspace)
    elif pm.deleted_at is not None or not pm.is_active:
        pm.deleted_at, pm.is_active, pm.role = None, True, GUEST
        pm.save()


def sync_board(project):
    """Make the board's customer Guests match its owner's people. Returns (added, removed)."""
    workspace = project.workspace
    owner = board_owner(project)
    allowed = set()
    if owner is not None:
        allowed = set(
            CustomerContact.objects.filter(customer_id=owner, is_active=True, user__isnull=False).values_list(
                "user_id", flat=True
            )
        )
    added = removed = 0
    for user_id in allowed:
        contact = CustomerContact.objects.filter(customer_id=owner, user_id=user_id).select_related("user").first()
        if _is_staff(workspace, contact.user):
            continue
        if not ProjectMember.objects.filter(project=project, member_id=user_id, is_active=True).exists():
            _add_guest(project, contact.user)
            added += 1
    # Customer people who should no longer be here (another customer's, deactivated, or the board stopped
    # being this customer's own). Only guests who are portal contacts are removed; staff are never touched.
    contact_users = set(
        CustomerContact.all_objects.filter(workspace=workspace, user__isnull=False).values_list("user_id", flat=True)
    )
    for pm in ProjectMember.objects.filter(project=project, is_active=True, role=GUEST):
        if pm.member_id in contact_users and pm.member_id not in allowed and not _is_staff(workspace, pm.member):
            pm.is_active = False
            pm.save()
            removed += 1
    if allowed and not project.guest_view_all_features:
        Project.objects.filter(pk=project.pk).update(guest_view_all_features=True)
    return added, removed


def sync_customer(customer):
    for board in CustomerBoard.objects.filter(customer=customer).select_related("project__workspace"):
        sync_board(board.project)
