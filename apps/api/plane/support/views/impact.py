# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Customer impact of internal work items (how many clients a fix affects)."""

from django.db.models import Q
from rest_framework import status
from rest_framework.response import Response

from plane.db.models import Issue, IssueRelation, Project, ProjectMember
from plane.support.models import SupportTicket
from plane.support.services.impact import linked_tickets, summarise
from plane.support.views.base import ADMIN, SupportTeamView

ORDERS = {"customers": "customer_count", "tickets": "ticket_count", "open_tickets": "open_ticket_count"}


def _projects_of(view):
    """Projects whose items the caller may see (all of them for workspace admins)."""
    if view.member.role >= ADMIN:
        return Project.objects.filter(workspace=view.workspace).values_list("id", flat=True)
    return ProjectMember.objects.filter(
        workspace=view.workspace, member=view.request.user, is_active=True, role__gte=15
    ).values_list("project_id", flat=True)


class IssueCustomerImpactView(SupportTeamView):
    """GET: customers and tickets affected by one work item."""

    def get(self, request, slug, issue_id):
        issue = Issue.issue_objects.filter(pk=issue_id, workspace=self.workspace).first()
        if issue is None or issue.project_id not in set(_projects_of(self)):
            return Response(status=status.HTTP_404_NOT_FOUND)
        if SupportTicket.objects.filter(issue_id=issue.id).exists():
            # A ticket is the impact, not the thing that has one.
            return Response({**summarise([]), "is_ticket": True})
        return Response({**summarise(linked_tickets(self.workspace, [issue.id]).get(issue.id, [])), "is_ticket": False})


class CustomerImpactListView(SupportTeamView):
    """GET: internal work items with customer impact, to sort and filter on.

    Query: project, min_customers, min_tickets, order (customers | tickets | open_tickets, prefix `-` for descending, default -customers), limit, offset.
    """

    def get(self, request, slug):
        params = request.query_params
        issues = Issue.issue_objects.filter(workspace=self.workspace, project_id__in=_projects_of(self))
        if params.get("project"):
            issues = issues.filter(project_id=params["project"])
        ticket_issue_ids = SupportTicket.objects.filter(workspace=self.workspace).values("issue_id")
        issues = issues.exclude(id__in=ticket_issue_ids).select_related("project", "state")
        # Only items that have a relation can have impact: narrow before computing.
        related = IssueRelation.objects.filter(workspace=self.workspace, deleted_at__isnull=True).filter(
            Q(issue_id__in=ticket_issue_ids) | Q(related_issue_id__in=ticket_issue_ids)
        )
        issues = issues.filter(Q(id__in=related.values("issue_id")) | Q(id__in=related.values("related_issue_id")))
        by_issue = {i.id: i for i in issues}
        linked = linked_tickets(self.workspace, by_issue.keys())
        rows = []
        for issue_id, tickets in linked.items():
            issue = by_issue.get(issue_id)
            if issue is None:
                continue
            summary = summarise(tickets)
            rows.append(
                {
                    "issue": str(issue.id),
                    "key": f"{issue.project.identifier}-{issue.sequence_id}",
                    "name": issue.name,
                    "project": str(issue.project_id),
                    "state_name": issue.state.name if issue.state else None,
                    "state_group": issue.state.group if issue.state else None,
                    "customer_count": summary["customer_count"],
                    "ticket_count": summary["ticket_count"],
                    "open_ticket_count": summary["open_ticket_count"],
                }
            )
        def number(name):
            try:
                return int(params.get(name, 0))
            except ValueError:
                return 0

        rows = [
            r
            for r in rows
            if r["customer_count"] >= number("min_customers") and r["ticket_count"] >= number("min_tickets")
        ]
        order = params.get("order", "-customers")
        field = ORDERS.get(order.lstrip("-"), "customer_count")
        rows.sort(key=lambda r: (r[field], r["ticket_count"], r["key"]), reverse=order.startswith("-") or order not in ORDERS)
        total = len(rows)
        limit = min(max(number("limit") or 50, 1), 200)
        offset = max(number("offset"), 0)
        return Response({"results": rows[offset : offset + limit], "total": total, "limit": limit, "offset": offset})


class CustomerImpactCountsView(SupportTeamView):
    """GET ?ids=a,b,c: {issue id: customers affected} for the rows of a list page, in one query. Zero is left out."""

    def get(self, request, slug):
        import uuid

        from plane.support.services.impact import customer_count_expression

        ids = []
        for raw in (request.query_params.get("ids") or "").split(",")[:500]:
            try:
                ids.append(uuid.UUID(raw.strip()))
            except ValueError:
                continue
        rows = (
            Issue.issue_objects.filter(workspace=self.workspace, pk__in=ids, project_id__in=_projects_of(self))
            .annotate(customers=customer_count_expression())
            .filter(customers__gt=0)
            .values_list("pk", "customers")
        )
        return Response({str(pk): n for pk, n in rows})
