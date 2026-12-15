# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Merge a duplicate ticket into another, and the search the merge picker uses."""

import re

from django.core.exceptions import ValidationError
from django.db.models import Q
from rest_framework import status
from rest_framework.response import Response

from plane.db.models import ProjectMember
from plane.support.models import SupportTicket
from plane.support.serializers import SupportTicketSerializer
from plane.support.services.merge import MergeError, merge_tickets, ticket_key, unmerge_ticket
from plane.support.views.base import ADMIN, SupportTeamView
from plane.support.views.team import ticket_queryset

KEY = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)-(\d+)$")


def _can_work_on(view, ticket):
    """Workspace admins, or active members of the ticket's project."""
    if view.member.role >= ADMIN:
        return True
    return ProjectMember.objects.filter(
        project_id=ticket.issue.project_id, member=view.request.user, is_active=True, role__gte=15
    ).exists()


def find_ticket(workspace, ref):
    """A ticket by id or by key such as SUP-12, only within the workspace."""
    ref = str(ref or "").strip()
    qs = ticket_queryset(workspace)
    match = KEY.match(ref)
    if match:
        return qs.filter(issue__project__identifier__iexact=match.group(1), issue__sequence_id=int(match.group(2))).first()
    try:
        return qs.filter(pk=ref).first()
    except (ValueError, TypeError, ValidationError):  # not a uuid
        return None


class TicketMergeView(SupportTeamView):
    """POST {into: <ticket id or key>}: merge this ticket (the duplicate) into another one."""

    def post(self, request, slug, pk):
        source = ticket_queryset(self.workspace).filter(pk=pk).first()
        target = find_ticket(self.workspace, request.data.get("into"))
        if source is None or target is None:
            return Response({"error": "Ticket not found"}, status=status.HTTP_404_NOT_FOUND)
        if not (_can_work_on(self, source) and _can_work_on(self, target)):
            return Response(
                {"error": "You need to be a member of both projects to merge these tickets"},
                status=status.HTTP_403_FORBIDDEN,
            )
        try:
            result = merge_tickets(source, target, request.user, is_admin=self.member.role >= ADMIN)
        except MergeError as exc:
            return Response({"error": exc.message}, status=exc.status)
        target = ticket_queryset(self.workspace).get(pk=target.pk)
        return Response({**SupportTicketSerializer(target).data, "merge": result})


class TicketUnmergeView(SupportTeamView):
    """POST: undo the merge of this (merged) ticket. Project members; after the target was closed, admins only."""

    def post(self, request, slug, pk):
        source = ticket_queryset(self.workspace).filter(pk=pk).first()
        if source is None:
            return Response({"error": "Ticket not found"}, status=status.HTTP_404_NOT_FOUND)
        if not _can_work_on(self, source) or (
            source.merged_into_id and not _can_work_on(self, source.merged_into)
        ):
            return Response(
                {"error": "You need to be a member of both projects to undo this merge"},
                status=status.HTTP_403_FORBIDDEN,
            )
        try:
            result = unmerge_ticket(source, request.user, is_admin=self.member.role >= ADMIN)
        except MergeError as exc:
            return Response({"error": exc.message}, status=exc.status)
        source = ticket_queryset(self.workspace).get(pk=source.pk)
        return Response({**SupportTicketSerializer(source).data, "unmerge": result})


class TicketSearchView(SupportTeamView):
    """GET ?q=&exclude=<ticket id>: open tickets matching a key or words in the title, for the merge picker."""

    def get(self, request, slug):
        q = (request.query_params.get("q") or "").strip()
        qs = ticket_queryset(self.workspace).filter(merged_into__isnull=True).exclude(
            issue__state__group__in=("cancelled",)
        )
        exclude = request.query_params.get("exclude")
        if exclude:
            qs = qs.exclude(pk=exclude)
        member_projects = ProjectMember.objects.filter(member=request.user, is_active=True, role__gte=15).values(
            "project_id"
        )
        if self.member.role < ADMIN:
            qs = qs.filter(issue__project_id__in=member_projects)
        match = KEY.match(q)
        if match:
            qs = qs.filter(
                Q(issue__project__identifier__iexact=match.group(1), issue__sequence_id=int(match.group(2)))
                | Q(issue__name__icontains=q)
            )
        elif q:
            qs = qs.filter(Q(issue__name__icontains=q) | Q(customer__name__icontains=q))
        qs = qs.order_by("-issue__created_at")[:15]
        return Response(
            [
                {
                    "id": str(t.id),
                    "key": ticket_key(t),
                    "name": t.issue.name,
                    "customer": str(t.customer_id) if t.customer_id else None,
                    "customer_name": t.customer.name if t.customer else None,
                    "state_name": t.issue.state.name if t.issue.state else None,
                    "state_group": t.issue.state.group if t.issue.state else None,
                }
                for t in qs
            ]
        )
