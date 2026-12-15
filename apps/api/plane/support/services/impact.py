# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Customer impact of an internal work item: which customers and tickets are waiting on it.

Computed from relations between the work item and support tickets (any relation type, either direction), plus the
tickets that were merged into a linked ticket, because their customers are affected by the same problem.
"""

from collections import defaultdict

from django.db.models import Q

from plane.db.models import IssueRelation
from plane.support.models import SupportTicket

CLOSED_GROUPS = ("completed", "cancelled")


def _ticket_row(ticket):
    issue = ticket.issue
    state = issue.state
    return {
        "id": str(ticket.id),
        "issue": str(issue.id),
        "key": f"{issue.project.identifier}-{issue.sequence_id}",
        "name": issue.name,
        "priority": issue.priority,
        "state_name": state.name if state else None,
        "state_group": state.group if state else None,
        "is_open": not state or state.group not in CLOSED_GROUPS,
        "customer": str(ticket.customer_id) if ticket.customer_id else None,
        "customer_name": ticket.customer.name if ticket.customer else None,
        "merged": ticket.merged_into_id is not None,
    }


def linked_tickets(workspace, issue_ids):
    """{internal issue id: [SupportTicket, ...]} for the given issues."""
    issue_ids = list(issue_ids)
    if not issue_ids:
        return {}
    relations = IssueRelation.objects.filter(
        Q(issue_id__in=issue_ids) | Q(related_issue_id__in=issue_ids), workspace=workspace, deleted_at__isnull=True
    ).values_list("issue_id", "related_issue_id")
    pairs = set()
    wanted = set(issue_ids)
    for a, b in relations:
        if a in wanted:
            pairs.add((a, b))
        if b in wanted:
            pairs.add((b, a))
    other_ids = {o for _, o in pairs}
    tickets = {
        t.issue_id: t
        for t in SupportTicket.objects.filter(
            workspace=workspace, issue_id__in=other_ids, issue__deleted_at__isnull=True
        ).select_related("issue__project", "issue__state", "customer")
    }
    merged = defaultdict(list)
    for t in SupportTicket.objects.filter(
        workspace=workspace, merged_into_id__in=[t.id for t in tickets.values()], issue__deleted_at__isnull=True
    ).select_related("issue__project", "issue__state", "customer"):
        merged[t.merged_into_id].append(t)
    ticket_issue_ids = set(tickets)
    out = defaultdict(dict)
    for internal, other in pairs:
        ticket = tickets.get(other)
        # A ticket linked to another ticket (for example the duplicate relation of a merge) is not an internal item.
        if ticket is None or internal in ticket_issue_ids:
            continue
        out[internal][ticket.id] = ticket
        for extra in merged.get(ticket.id, []):
            out[internal][extra.id] = extra
    return {issue: list(by_id.values()) for issue, by_id in out.items()}


def summarise(tickets):
    rows = [_ticket_row(t) for t in tickets]
    rows.sort(key=lambda r: (not r["is_open"], r["key"]))
    customers = {}
    for r in rows:
        if not r["customer"]:
            continue
        c = customers.setdefault(
            r["customer"], {"id": r["customer"], "name": r["customer_name"], "ticket_count": 0, "open_ticket_count": 0}
        )
        c["ticket_count"] += 1
        c["open_ticket_count"] += r["is_open"]
    return {
        "customer_count": len(customers),
        "ticket_count": len(rows),
        "open_ticket_count": sum(r["is_open"] for r in rows),
        "customers": sorted(customers.values(), key=lambda c: (-c["open_ticket_count"], c["name"] or "")),
        "tickets": rows,
    }


# ---------------------------------------------------------------------------------------------------------------
# One SQL expression for the Work Items list: sort, filter and show the number of affected customers.


def customer_count_expression(outer="pk"):
    """Number of distinct customers affected by the work item row it is used on (0 for tickets and unlinked items).

    Same rule as `linked_tickets`, but as a subquery, so a list page costs no extra queries.
    """
    from django.db.models import Count, Exists, IntegerField, OuterRef, Subquery, Value
    from django.db.models.functions import Coalesce

    def linked_to_item(issue_ref):
        # The ticket's issue is related (either direction) to the item: `issue_ref` is the ticket's issue column.
        item = OuterRef(OuterRef(outer))
        return Exists(
            IssueRelation.objects.filter(deleted_at__isnull=True).filter(
                Q(issue_id=item, related_issue_id=OuterRef(issue_ref)) | Q(related_issue_id=item, issue_id=OuterRef(issue_ref))
            )
        )

    tickets = (
        SupportTicket.objects.filter(
            deleted_at__isnull=True, issue__deleted_at__isnull=True, customer_id__isnull=False
        )
        .filter(
            Q(linked_to_item("issue_id"))
            # a ticket merged into a linked ticket affects its customer as well
            | Q(Exists(
                SupportTicket.objects.filter(pk=OuterRef("merged_into_id"), deleted_at__isnull=True).filter(
                    Exists(
                        IssueRelation.objects.filter(deleted_at__isnull=True).filter(
                            Q(issue_id=OuterRef(OuterRef(OuterRef(outer))), related_issue_id=OuterRef("issue_id"))
                            | Q(related_issue_id=OuterRef(OuterRef(OuterRef(outer))), issue_id=OuterRef("issue_id"))
                        )
                    )
                )
            ))
        )
        .exclude(Exists(SupportTicket.objects.filter(issue_id=OuterRef(OuterRef(outer)))))
        .order_by()
        .values("workspace_id")
        .annotate(n=Count("customer_id", distinct=True))
        .values("n")
    )
    return Coalesce(Subquery(tickets, output_field=IntegerField()), Value(0))
