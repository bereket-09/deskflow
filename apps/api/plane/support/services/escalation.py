# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
Automatic L1 -> L2 -> L3 escalation.

- A P1 (urgent) ticket nobody has answered by the end of its first-response window moves to L2; if it is still
  unanswered one more window later it moves to L3.
- Any other ticket that breaches an SLA clock moves to L2 once.
The person is the L2 / L3 region member who is on call (the customer's region first), then on shift, then anyone at
that level. They are assigned (added next to the current assignees) and told in the app. Nothing is emailed.
"""

import logging
from datetime import timedelta

from django.utils import timezone

from plane.db.models import IssueAssignee, ProjectMember
from plane.support.models import OnCallShift, RegionMembership, SupportTicket, TicketEscalation
from plane.support.services.assignment import not_an_agent
from plane.support.services.regions import active_members, on_shift

logger = logging.getLogger("plane.support")

DEFAULT_WINDOW_MINUTES = 30
P1 = "urgent"


def pick_for_level(ticket: SupportTicket, level: str, now=None):
    """The best L2 / L3 person for this ticket, or None. Ranking: on call in the customer's region, on call
    anywhere, on shift in the customer's region, on shift anywhere, any member of that level."""
    now = now or timezone.now()
    issue = ticket.issue
    project_people = set(
        ProjectMember.objects.filter(project_id=issue.project_id, is_active=True, role__gte=15)
        .exclude(not_an_agent("member__"))
        .values_list("member_id", flat=True)
    )
    rows = [
        m
        for m in RegionMembership.objects.filter(
            region__workspace_id=ticket.workspace_id, level=level, ends_on__isnull=True, user__is_active=True
        ).select_related("region", "user")
        if m.user_id in project_people
    ]
    rows = [m for m in rows if m in active_members(m.region, now)]
    if not rows:
        return None
    home = ticket.customer.region_id if ticket.customer_id else None
    shift = on_shift(ticket.workspace_id, now) or {"on_shift": set(), "on_call": set()}
    called_home = (
        set(
            OnCallShift.objects.filter(region_id=home, starts_at__lte=now, ends_at__gt=now).values_list(
                "user_id", flat=True
            )
        )
        if home
        else set()
    )

    def rank(m):
        return (
            0 if m.user_id in called_home else 1 if m.user_id in shift["on_call"] else 2 if m.region_id == home and m.user_id in shift["on_shift"] else 3 if m.user_id in shift["on_shift"] else 4,
            str(m.user_id),
        )

    return min(rows, key=rank).user


def escalate(ticket: SupportTicket, to_level: str, reason: str, now=None):
    """Move the ticket to `to_level`, assign that level's person and notify them in app. Returns the user or None
    (nobody at that level: nothing changes, the next run tries again)."""
    from plane.support.services.sla_alerts import _in_app, recipients_for

    now = now or timezone.now()
    person = pick_for_level(ticket, to_level, now)
    if person is None:
        return None
    issue = ticket.issue
    previous = ticket.escalation_level
    TicketEscalation.objects.create(
        ticket=ticket, from_level=previous, to_level=to_level, reason=reason, escalated_by=None
    )
    ticket.escalation_level = to_level
    ticket.save(update_fields=["escalation_level", "updated_at"])
    if not IssueAssignee.objects.filter(issue_id=issue.id, assignee=person).exists():
        IssueAssignee.objects.create(
            issue=issue, assignee=person, project_id=issue.project_id, workspace_id=issue.workspace_id
        )
    key = f"{issue.project.identifier}-{issue.sequence_id}"
    text = f"{key} escalated {previous.upper()} to {to_level.upper()} ({reason}): {issue.name}"
    others = [u for u in recipients_for(ticket) if u.id != person.id]
    try:
        _in_app(ticket, [person] + others, text)
    except Exception:
        logger.exception("Escalation notice failed for %s", key)
    return person


def window_minutes(ticket: SupportTicket) -> int:
    try:
        return ticket.sla.first_response_target or DEFAULT_WINDOW_MINUTES
    except Exception:
        return DEFAULT_WINDOW_MINUTES


def due_level(ticket: SupportTicket, now=None):
    """(to_level, reason) when the ticket should move up now, else None."""
    now = now or timezone.now()
    try:
        sla = ticket.sla
    except Exception:
        return None
    level = ticket.escalation_level
    p1 = ticket.issue.priority == P1
    unanswered_late = (
        ticket.first_response_at is None and sla.first_response_due_at is not None and sla.first_response_due_at <= now
    )
    if level == "l1":
        if p1 and unanswered_late:
            return "l2", "P1 not acknowledged within its first-response window"
        if sla.resolved_at is None and (
            (ticket.first_response_at is None and sla.first_response_breached_at) or sla.resolution_breached_at
        ):
            return "l2", "SLA breached"
    elif level == "l2" and p1 and unanswered_late:
        last = ticket.escalations.order_by("-created_at").first()
        since = last.created_at if last else sla.first_response_due_at
        if since + timedelta(minutes=window_minutes(ticket)) <= now:
            return "l3", "P1 still not acknowledged one window after L2 escalation"
    return None


def escalate_due(now=None) -> int:
    """Check every open ticket; returns how many were escalated."""
    now = now or timezone.now()
    tickets = (
        SupportTicket.objects.filter(
            deleted_at__isnull=True,
            merged_into__isnull=True,
            escalation_level__in=("l1", "l2"),
            issue__deleted_at__isnull=True,
            issue__archived_at__isnull=True,
        )
        .exclude(issue__state__group__in=("completed", "cancelled"))
        .select_related("issue__project", "customer", "sla")
    )
    moved = 0
    for ticket in tickets.iterator():
        try:
            due = due_level(ticket, now)
            if due is None:
                continue
            level, reason = due
            if escalate(ticket, level, reason, now) is None and level == "l2" and ticket.issue.priority == P1:
                # nobody at L2: go straight to L3 rather than leave a P1 unanswered
                if escalate(ticket, "l3", reason + " (no L2 available)", now) is not None:
                    moved += 1
                continue
            moved += 1
        except Exception:
            logger.exception("Auto-escalation failed for ticket %s", ticket.pk)
    return moved
