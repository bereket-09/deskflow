# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
SLA clocks, computed from a ticket's state history.

A clock runs only inside the policy's calendar (24/7, or business hours minus holidays) and not while the
ticket sits in a pause state (the desk's "Waiting on customer" plus any extra states of the policy). The
pauses come from the work item's `state` activity rows, so moving a ticket in and out of a waiting state
always shows up in the timers, whoever did it.
"""

# Python imports
from datetime import datetime, time, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo

# Django imports
from django.db.models import Q
from django.utils import timezone

# Module imports
from plane.db.models import IssueActivity, State
from plane.support.models import SLAPolicy, SLATarget, SupportTicket, TicketSLA

CLOSED_GROUPS = ("completed", "cancelled")
MAX_DAYS = 800  # how far ahead a due time is searched before giving up


def _zone(name):
    try:
        return ZoneInfo(name or "UTC")
    except Exception:
        return ZoneInfo("UTC")


def calendar_windows(calendar, start):
    """Yield (begin, end) UTC windows in which the clock runs, beginning on the day of `start`."""
    zone = _zone(calendar.time_zone)
    day = start.astimezone(zone).date()
    holidays = {h.date for h in calendar.holidays.filter(deleted_at__isnull=True)}
    days = set(calendar.business_days or [])
    for i in range(MAX_DAYS):
        d = day + timedelta(days=i)
        if calendar.is_24x7:
            begin = datetime.combine(d, time.min, tzinfo=zone)
            end = datetime.combine(d + timedelta(days=1), time.min, tzinfo=zone)
        else:
            if d.weekday() not in days or d in holidays:
                continue
            begin = datetime.combine(d, calendar.start_time, tzinfo=zone)
            end = datetime.combine(d, calendar.end_time, tzinfo=zone)
            if end <= begin:
                continue
        yield begin.astimezone(dt_timezone.utc), end.astimezone(dt_timezone.utc)


def _subtract(window, pauses):
    """Pieces of `window` outside the (sorted, merged) pauses. A pause end of None means "still paused"."""
    pieces = []
    cur, end = window
    for p_start, p_end in pauses:
        p_end = p_end or datetime.max.replace(tzinfo=dt_timezone.utc)
        if p_end <= cur or p_start >= end:
            continue
        if p_start > cur:
            pieces.append((cur, p_start))
        cur = max(cur, p_end)
        if cur >= end:
            break
    if cur < end:
        pieces.append((cur, end))
    return pieces


def active_windows(calendar, start, pauses):
    for window in calendar_windows(calendar, start):
        for begin, end in _subtract(window, pauses):
            if end > start:
                yield max(begin, start), end


def add_working_minutes(calendar, start, minutes, pauses):
    """When `minutes` of running clock have passed since `start`; None while an open pause blocks it."""
    remaining = float(minutes)
    for begin, end in active_windows(calendar, start, pauses):
        length = (end - begin).total_seconds() / 60
        if length >= remaining:
            return begin + timedelta(minutes=remaining)
        remaining -= length
    return None


def elapsed_working_minutes(calendar, start, end, pauses):
    if end <= start:
        return 0.0
    total = 0.0
    for begin, stop in active_windows(calendar, start, pauses):
        if begin >= end:
            break
        total += (min(stop, end) - begin).total_seconds() / 60
    return total


# ---------------------------------------------------------------- state history


def state_history(ticket):
    """(initial_state_id, [(when, new_state_id), ...]) from the work item's state activity."""
    rows = list(
        IssueActivity.objects.filter(issue_id=ticket.issue_id, field="state", verb="updated")
        .order_by("created_at")
        .values_list("created_at", "old_identifier", "new_identifier")
    )
    if not rows:
        return ticket.issue.state_id, []
    initial = rows[0][1]
    return initial, [(when, new) for when, _, new in rows]


def timeline_facts(ticket, pause_ids):
    """Pause intervals, the time the ticket was last resolved and how often it was reopened."""
    groups = dict(State.objects.filter(project_id=ticket.issue.project_id).values_list("id", "group"))
    initial, changes = state_history(ticket)
    pauses, resolved_at, reopens = [], None, 0
    open_pause = None
    state, since = initial, ticket.issue.created_at
    closed = groups.get(state) in CLOSED_GROUPS
    if closed:
        resolved_at = since
    if state in pause_ids:
        open_pause = since
    for when, new in changes:
        if new in pause_ids and open_pause is None:
            open_pause = when
        elif new not in pause_ids and open_pause is not None:
            pauses.append((open_pause, when))
            open_pause = None
        now_closed = groups.get(new) in CLOSED_GROUPS
        if now_closed and not closed:
            resolved_at = when
        elif closed and not now_closed:
            reopens += 1
            resolved_at = None
        closed = now_closed
    if open_pause is not None:
        pauses.append((open_pause, None))
    return pauses, (resolved_at if closed else None), reopens, closed


# ---------------------------------------------------------------- policy lookup


def find_target(ticket):
    """(policy, target) for the ticket's priority and customer tier, or (None, None)."""
    issue = ticket.issue
    tier = ticket.customer.sla_tier if ticket.customer_id else ""
    policies = (
        SLAPolicy.objects.filter(workspace_id=ticket.workspace_id, is_active=True)
        .filter(Q(desk_id=ticket.desk_id) | Q(desk__isnull=True))
        .select_related("calendar")
    )
    # A policy of the desk beats a workspace-wide one.
    for policy in sorted(policies, key=lambda p: p.desk_id is None):
        rows = list(SLATarget.objects.filter(policy=policy, priority=issue.priority))
        for wanted in (tier, ""):
            for row in rows:
                if row.tier == wanted:
                    return policy, row
    return None, None


# ---------------------------------------------------------------- refresh


def refresh_sla(ticket, now=None, save=True):
    """Recompute the ticket's SLA row. The returned row has `.alerts`: [(kind, "warn" | "breach")] still to send."""
    now = now or timezone.now()
    ticket = SupportTicket.objects.select_related("issue", "desk", "customer").get(pk=ticket.pk)
    sla, _ = TicketSLA.objects.get_or_create(ticket=ticket)
    policy, target = find_target(ticket)
    pause_ids = {ticket.desk.waiting_state_id} if ticket.desk.waiting_state_id else set()
    if policy is not None:
        pause_ids |= set(policy.pause_state_ids or [])
    pauses, resolved_at, reopens, closed = timeline_facts(ticket, pause_ids)
    sla.resolved_at = resolved_at
    sla.reopen_count = reopens
    sla.computed_at = now
    sla.policy = policy
    sla.alerts = []
    fields = ["first_response", "resolution"]
    if target is None:
        for f in fields:
            for suffix in ("target", "due_at", "warn_at", "breached_at", "minutes_used"):
                setattr(sla, f"{f}_{suffix}", None)
        sla.is_paused = False
        if save:
            sla.save()
        return sla

    calendar = policy.calendar
    start = ticket.issue.created_at
    paused_now = bool(pauses) and pauses[-1][1] is None and not closed
    sla.is_paused = paused_now
    pct = max(1, min(policy.warn_at_percent or 80, 100))
    stops = {
        "first_response": ticket.first_response_at or (resolved_at if closed else None),
        "resolution": resolved_at if closed else None,
    }
    targets = {"first_response": target.first_response_minutes, "resolution": target.resolution_minutes}
    for f in fields:
        minutes = targets[f]
        stop = stops[f]
        due = add_working_minutes(calendar, start, minutes, pauses)
        warn = add_working_minutes(calendar, start, minutes * pct / 100, pauses)
        sla_target = minutes
        setattr(sla, f"{f}_target", sla_target)
        setattr(sla, f"{f}_due_at", due)
        setattr(sla, f"{f}_warn_at", warn)
        setattr(sla, f"{f}_minutes_used", round(elapsed_working_minutes(calendar, start, stop or now, pauses)))
        breached = due is not None and (stop or now) > due
        setattr(sla, f"{f}_breached_at", due if breached else None)
        if stop is None:
            if breached and getattr(sla, f"{f}_alerted_at") is None:
                sla.alerts.append((f, "breach"))
            elif warn is not None and warn <= now and getattr(sla, f"{f}_warned_at") is None and not breached:
                sla.alerts.append((f, "warn"))
    if save:
        sla.save()
    return sla


def clock_payload(sla, kind, ticket, now=None):
    """What the UI shows for one clock: running | paused | met | breached | none, and minutes left."""
    now = now or timezone.now()
    target = getattr(sla, f"{kind}_target")
    if target is None:
        return {"status": "none"}
    due = getattr(sla, f"{kind}_due_at")
    used = getattr(sla, f"{kind}_minutes_used") or 0
    breached_at = getattr(sla, f"{kind}_breached_at")
    stopped = (
        ticket.first_response_at is not None or sla.resolved_at is not None
        if kind == "first_response"
        else sla.resolved_at is not None
    )
    if stopped:
        status = "breached" if breached_at else "met"
    elif breached_at:
        status = "breached"
    elif sla.is_paused:
        status = "paused"
    else:
        status = "running"
    return {
        "status": status,
        "target_minutes": target,
        "used_minutes": used,
        "remaining_minutes": target - used,
        "due_at": due,
        "warn": status == "running"
        and getattr(sla, f"{kind}_warn_at") is not None
        and getattr(sla, f"{kind}_warn_at") <= now,
    }


def sla_payload(ticket):
    try:
        sla = ticket.sla
    except TicketSLA.DoesNotExist:
        return None
    return {
        "policy": str(sla.policy_id) if sla.policy_id else None,
        "paused": sla.is_paused,
        "resolved_at": sla.resolved_at,
        "first_response": clock_payload(sla, "first_response", ticket),
        "resolution": clock_payload(sla, "resolution", ticket),
    }
