# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Auto-assignment: the available agent with the fewest open tickets, preferring one whose skills match a label."""

from django.db.models import Count, Q
from django.utils import timezone

from plane.db.models import IssueAssignee, ProjectMember
from plane.support.models import AgentAvailability, AgentStatus, AutoAssignSetting, OnCallShift, SupportTicket
from plane.support.services.regions import on_shift


# Jira's name for a deleted account; imported as a placeholder, never a real person to route work to
FORMER_USER = "Former user"


def not_an_agent(prefix: str = "") -> Q:
    """Accounts that can't work tickets: bots (e.g. the imported "Automation for Jira") and deleted Jira users."""
    return Q(**{f"{prefix}is_bot": True}) | Q(**{f"{prefix}display_name": FORMER_USER})


def _region_on_call(ticket: SupportTicket, agents):
    """Candidates who are on call right now in the ticket customer's region (empty when none / no region)."""
    region_id = ticket.customer.region_id if ticket.customer_id else None
    if not region_id:
        return []
    now = timezone.now()
    called = set(
        OnCallShift.objects.filter(region_id=region_id, starts_at__lte=now, ends_at__gt=now).values_list(
            "user_id", flat=True
        )
    )
    return [a for a in agents if a.user_id in called]


def pick_agent(ticket: SupportTicket):
    issue = ticket.issue
    member_ids = (
        ProjectMember.objects.filter(project_id=issue.project_id, is_active=True, role__gte=15)
        .exclude(not_an_agent("member__"))
        .values_list("member_id", flat=True)
    )
    agents = list(
        AgentAvailability.objects.filter(
            workspace_id=ticket.workspace_id, status=AgentStatus.AVAILABLE, user_id__in=member_ids
        ).select_related("user")
    )
    if not agents:
        return None
    load = dict(
        IssueAssignee.objects.filter(
            assignee_id__in=[a.user_id for a in agents],
            issue__project_id=issue.project_id,
            issue__deleted_at__isnull=True,
        )
        .exclude(issue__state__group__in=("completed", "cancelled"))
        .values("assignee_id")
        .annotate(n=Count("id"))
        .values_list("assignee_id", "n")
    )
    agents = [a for a in agents if load.get(a.user_id, 0) < a.max_open_tickets]
    if not agents:
        return None
    # Regions configured: only people on shift now (by region time zone) are candidates, the on-call person first.
    # Nobody on shift -> fall back to every available agent rather than leaving the ticket unassigned.
    labels = {n.lower() for n in issue.labels.values_list("name", flat=True)}
    # The customer's region comes first: its on-call agent, when that person can take the ticket.
    region_pick = _region_on_call(ticket, agents)
    if region_pick:
        return min(region_pick, key=lambda a: (load.get(a.user_id, 0), str(a.user_id))).user
    shift = on_shift(ticket.workspace_id)
    if shift is not None:
        on_now = [a for a in agents if a.user_id in shift["on_shift"]]
        called = [a for a in on_now if a.user_id in shift["on_call"]]
        agents = called or on_now or agents
    skilled = [a for a in agents if labels & {s.lower() for s in a.skills}]
    pool = skilled or agents
    return min(pool, key=lambda a: (load.get(a.user_id, 0), str(a.user_id))).user


def auto_assign(ticket: SupportTicket):
    """Assign an unassigned ticket when the desk has auto-assignment on. Returns the user or None."""
    if not AutoAssignSetting.objects.filter(desk_id=ticket.desk_id, is_enabled=True).exists():
        return None
    issue = ticket.issue
    if IssueAssignee.objects.filter(issue_id=issue.id).exists():
        return None
    user = pick_agent(ticket)
    if user is not None:
        IssueAssignee.objects.create(
            issue=issue, assignee=user, project_id=issue.project_id, workspace_id=issue.workspace_id
        )
        from plane.support.services.sla_alerts import notify_assigned

        notify_assigned(ticket, user)
    return user
