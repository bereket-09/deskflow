# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Agile sprint and project analytics calculations using batched SQL queries."""

# Python imports
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime, time, timedelta, timezone as dt_timezone

# Django imports
from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.utils import timezone

# Module imports
from plane.agile.models import ACTIVE, CLOSED, PLANNED
from plane.db.models import Cycle, CycleIssue, Issue, IssueActivity, State
from plane.timetracking.models import IssueEstimate, WorkLog

STATE_GROUPS = ("backlog", "unstarted", "started", "completed", "cancelled")
MAX_BURNDOWN_DAYS = 180
CARRYOVER_GRACE = timedelta(seconds=2)


def _utc_date(dt):
    return dt.astimezone(dt_timezone.utc).date()


def _end_of_day(day):
    return datetime.combine(day, time.max, tzinfo=dt_timezone.utc)


def _start_of_day(day):
    return datetime.combine(day, time.min, tzinfo=dt_timezone.utc)


def _parse_points(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _cycle_state(cycle):
    return getattr(cycle, "sprint_state", None)


def derive_status(cycle, now=None):
    """Stored sprint state wins; otherwise derive from archive flag and cycle dates."""
    now = now or timezone.now()
    if cycle.archived_at is not None:
        return CLOSED
    state = _cycle_state(cycle)
    if state is not None:
        return state.status
    if cycle.end_date and cycle.end_date < now:
        return CLOSED
    if cycle.start_date and cycle.start_date <= now and (cycle.end_date is None or now <= cycle.end_date):
        return ACTIVE
    return PLANNED


def _sprint_bounds(cycle, now=None):
    """Return (start_cutoff, end_cutoff, chart_start, chart_end, has_dates) for a cycle."""
    now = now or timezone.now()
    state = _cycle_state(cycle)
    started_at = state.started_at if state else None
    completed_at = state.completed_at if state else None
    status = derive_status(cycle, now)

    start_cutoff = started_at or cycle.start_date or cycle.created_at
    if status == CLOSED:
        end_cutoff = completed_at or cycle.end_date or now
    else:
        end_cutoff = now

    has_dates = bool(cycle.start_date or started_at)
    chart_start = _utc_date(cycle.start_date or start_cutoff)
    if cycle.end_date:
        chart_end = _utc_date(cycle.end_date)
        if completed_at and _utc_date(completed_at) > chart_end:
            chart_end = _utc_date(completed_at)
    elif completed_at:
        chart_end = _utc_date(completed_at)
    else:
        chart_end = max(chart_start, _utc_date(now))

    if (chart_end - chart_start).days > MAX_BURNDOWN_DAYS:
        chart_end = chart_start + timedelta(days=MAX_BURNDOWN_DAYS)
    if chart_end < chart_start:
        chart_end = chart_start
    return start_cutoff, end_cutoff, chart_start, chart_end, has_dates


def _valid_issues_qs(project_id):
    return Issue.issue_objects.filter(project_id=project_id).filter(Q(type__isnull=True) | Q(type__is_epic=False))


def serialize_sprint(cycle):
    state = _cycle_state(cycle)
    return {
        "id": str(cycle.id),
        "name": cycle.name,
        "status": derive_status(cycle),
        "goal": state.goal if state else "",
        "start_date": cycle.start_date.isoformat() if cycle.start_date else None,
        "end_date": cycle.end_date.isoformat() if cycle.end_date else None,
        "started_at": state.started_at.isoformat() if state and state.started_at else None,
        "completed_at": state.completed_at.isoformat() if state and state.completed_at else None,
    }


def list_sprints(project_id):
    """All project sprints ordered: active, planned, then closed (most recent first)."""
    cycles = list(Cycle.objects.filter(project_id=project_id).select_related("sprint_state"))
    rank = {ACTIVE: 0, PLANNED: 1, CLOSED: 2}
    far = timezone.now().replace(year=9999)

    def sort_key(cycle):
        status = derive_status(cycle)
        if status == CLOSED:
            state = _cycle_state(cycle)
            ended = (state.completed_at if state and state.completed_at else None) or cycle.end_date or cycle.created_at
            return (rank[status], -ended.timestamp(), cycle.sort_order)
        anchor = cycle.start_date or far
        return (rank.get(status, 3), anchor.timestamp(), cycle.sort_order)

    cycles.sort(key=sort_key)
    return [serialize_sprint(c) for c in cycles]


def _load_cycle_bundle(project_id, cycles, include_time=False):
    """Load cycle memberships, issues, state history, and optional time tracking in flat SQL queries."""
    cycle_ids = [c.id for c in cycles]
    ci_map = {}
    candidate_ids = set()
    for cid, iid, created_at, deleted_at in CycleIssue.all_objects.filter(
        cycle_id__in=cycle_ids, project_id=project_id
    ).values_list("cycle_id", "issue_id", "created_at", "deleted_at"):
        ci_map[(cid, iid)] = (created_at, deleted_at)
        candidate_ids.add(iid)

    cycle_set = set(cycle_ids)
    cycle_acts = defaultdict(list)
    for iid, created_at, old_id, new_id in (
        IssueActivity.objects.filter(project_id=project_id, field="cycles")
        .filter(Q(new_identifier__in=cycle_ids) | Q(old_identifier__in=cycle_ids))
        .order_by("created_at", "id")
        .values_list("issue_id", "created_at", "old_identifier", "new_identifier")
    ):
        if iid is None:
            continue
        if new_id in cycle_set and old_id != new_id:
            cycle_acts[(new_id, iid)].append((created_at, "added"))
            candidate_ids.add(iid)
        if old_id in cycle_set and old_id != new_id:
            cycle_acts[(old_id, iid)].append((created_at, "removed"))
            candidate_ids.add(iid)

    issues = {}
    if candidate_ids:
        for row in (
            _valid_issues_qs(project_id)
            .filter(id__in=candidate_ids)
            .values(
                "id",
                "sequence_id",
                "name",
                "priority",
                "state_id",
                "state__name",
                "state__group",
                "state__color",
                "estimate_point__value",
                "completed_at",
                "created_at",
                "updated_at",
            )
        ):
            row["points"] = _parse_points(row["estimate_point__value"])
            issues[row["id"]] = row

    valid_ids = list(issues.keys())
    state_groups = dict(State.objects.filter(project_id=project_id).values_list("id", "group"))
    state_acts = defaultdict(list)
    if valid_ids:
        for iid, created_at, old_id, new_id in (
            IssueActivity.objects.filter(project_id=project_id, field="state", issue_id__in=valid_ids)
            .order_by("created_at", "id")
            .values_list("issue_id", "created_at", "old_identifier", "new_identifier")
        ):
            state_acts[iid].append((created_at, old_id, new_id))

    estimates = {}
    worklogs = defaultdict(lambda: ([], []))
    if include_time and valid_ids:
        for iid, orig, rem in IssueEstimate.objects.filter(
            project_id=project_id, issue_id__in=valid_ids
        ).values_list("issue_id", "original_minutes", "remaining_minutes"):
            estimates[iid] = (orig, rem)
        for iid, started_at, minutes in (
            WorkLog.objects.filter(project_id=project_id, issue_id__in=valid_ids)
            .order_by("started_at")
            .values_list("issue_id", "started_at", "minutes")
        ):
            times, prefix = worklogs[iid]
            times.append(started_at)
            prefix.append((prefix[-1] if prefix else 0) + minutes)

    return {
        "ci_map": ci_map,
        "cycle_acts": cycle_acts,
        "issues": issues,
        "state_groups": state_groups,
        "state_acts": state_acts,
        "estimates": estimates,
        "worklogs": worklogs,
    }


def _is_carryover_delete(state, deleted_at):
    return bool(state and state.completed_at and deleted_at and deleted_at >= state.completed_at - CARRYOVER_GRACE)


def _membership_timeline(cycle, state, start_cutoff, ci_row, act_rows):
    """Build chronological [(timestamp, 'added'|'removed')] membership events for one issue in a cycle."""
    if act_rows:
        events = list(act_rows)
        if events[0][1] == "removed" and ci_row is not None:
            events.insert(0, (min(start_cutoff, ci_row[0]), "added"))
        return events
    if ci_row is None:
        return []
    created_at, deleted_at = ci_row
    if state and state.started_at:
        added_at = created_at
    elif created_at <= cycle.created_at + timedelta(minutes=5) or created_at <= start_cutoff:
        added_at = start_cutoff
    else:
        added_at = created_at
    events = [(added_at, "added")]
    if deleted_at is not None and not _is_carryover_delete(state, deleted_at):
        events.append((deleted_at, "removed"))
    return events


def _is_in_sprint_at(events, cutoff):
    in_sprint = False
    for ts, kind in events:
        if ts > cutoff:
            break
        in_sprint = kind == "added"
    return in_sprint


def _issue_completed_at(issue, state_events, state_groups, cutoff):
    """Determine whether an issue was in the 'completed' state group at `cutoff`."""
    if state_events:
        if state_events[0][0] > cutoff:
            old_id = state_events[0][1]
            return state_groups.get(old_id) == "completed"
        last_new = None
        last_ts = None
        for ts, _, new_id in state_events:
            if ts > cutoff:
                break
            last_ts = ts
            last_new = new_id
        # Handle direct ORM state change without a trailing IssueActivity row
        if last_ts is not None and last_new != issue["state_id"]:
            if issue["completed_at"] and issue["completed_at"] <= cutoff:
                return issue["state__group"] == "completed"
        return state_groups.get(last_new) == "completed"

    if issue["completed_at"] is not None:
        return issue["completed_at"] <= cutoff
    if issue["state__group"] == "completed":
        return issue["updated_at"] <= cutoff
    return False


def _spent_minutes_at(worklog_entry, cutoff):
    times, prefix = worklog_entry
    if not times:
        return 0
    idx = bisect_right(times, cutoff)
    return prefix[idx - 1] if idx > 0 else 0


def _issue_metric_value(issue, metric, estimates, worklogs, cutoff, is_completed):
    if metric == "count":
        return 0.0 if is_completed else 1.0
    if metric == "points":
        return 0.0 if is_completed else issue["points"]
    # metric == "time" (minutes remaining)
    if is_completed:
        return 0.0
    orig, rem = estimates.get(issue["id"], (None, None))
    if orig is not None:
        spent = _spent_minutes_at(worklogs[issue["id"]], cutoff) if issue["id"] in worklogs else 0
        return float(max(orig - spent, 0))
    return float(rem or 0)


def _issue_scope_weight(issue, metric, estimates):
    if metric == "count":
        return 1.0
    if metric == "points":
        return issue["points"]
    orig, rem = estimates.get(issue["id"], (None, None))
    return float(orig if orig is not None else (rem or 0))


def _collect_sprint_memberships(bundle, project_id, cycle, start_cutoff, end_cutoff):
    """Return {issue_id: events} for all valid issues that touch `cycle`."""
    state = _cycle_state(cycle)
    timelines = {}
    for iid in bundle["issues"]:
        ci_row = bundle["ci_map"].get((cycle.id, iid))
        act_rows = bundle["cycle_acts"].get((cycle.id, iid), [])
        events = _membership_timeline(cycle, state, start_cutoff, ci_row, act_rows)
        if events:
            timelines[iid] = events
    return timelines


def _working_days_before(start, day, skip_weekends):
    """Working days in [start, day). Weekends (Sat/Sun) are skipped when skip_weekends is set."""
    if not skip_weekends:
        return (day - start).days
    return sum(1 for i in range((day - start).days) if (start + timedelta(days=i)).weekday() < 5)


def get_burndown(project, cycle, metric="points", skip_weekends=False):
    """Daily burndown series (ideal + remaining) and scope-change events for a sprint."""
    now = timezone.now()
    start_cutoff, end_cutoff, chart_start, chart_end, has_dates = _sprint_bounds(cycle, now)
    state = _cycle_state(cycle)
    bundle = _load_cycle_bundle(project.id, [cycle], include_time=(metric == "time"))
    timelines = _collect_sprint_memberships(bundle, project.id, cycle, start_cutoff, end_cutoff)

    issues = bundle["issues"]
    state_groups = bundle["state_groups"]
    state_acts = bundle["state_acts"]
    estimates = bundle["estimates"]
    worklogs = bundle["worklogs"]

    initial_value = 0.0
    for iid, events in timelines.items():
        if _is_in_sprint_at(events, start_cutoff):
            done_at_start = _issue_completed_at(issues[iid], state_acts[iid], state_groups, start_cutoff)
            initial_value += _issue_metric_value(issues[iid], metric, estimates, worklogs, start_cutoff, done_at_start)

    scope_changes = []
    daily_added = defaultdict(float)
    daily_removed = defaultdict(float)
    for iid, events in timelines.items():
        weight = _issue_scope_weight(issues[iid], metric, estimates)
        for ts, kind in events:
            if start_cutoff < ts <= end_cutoff:
                day_str = _utc_date(ts).isoformat()
                if kind == "added":
                    daily_added[day_str] += weight
                else:
                    daily_removed[day_str] += weight
                scope_changes.append(
                    {
                        "date": day_str,
                        "timestamp": ts.isoformat(),
                        "type": kind,
                        "issue_id": str(iid),
                        "issue_key": f"{project.identifier}-{issues[iid]['sequence_id']}",
                        "issue_name": issues[iid]["name"],
                        "value": round(weight, 2),
                    }
                )
    scope_changes.sort(key=lambda e: e["timestamp"])

    if not has_dates:
        return {
            "sprint": serialize_sprint(cycle),
            "metric": metric,
            "unit": "minutes" if metric == "time" else metric,
            "has_dates": False,
            "initial_value": round(initial_value, 2),
            "completed_value": 0.0,
            "remaining_value": round(initial_value, 2),
            "series": [],
            "scope_changes": scope_changes,
        }

    total_days = (chart_end - chart_start).days + 1
    ideal_end = _utc_date(cycle.end_date) if cycle.end_date else chart_end
    ideal_span = max(_working_days_before(chart_start, ideal_end, skip_weekends), 0)
    today = _utc_date(now)
    last_actual_day = (
        min(today, _utc_date(state.completed_at)) if (state and state.completed_at) else min(today, chart_end)
    )

    series = []
    latest_remaining = initial_value
    prev_completed_total = 0.0
    for idx in range(total_days):
        day = chart_start + timedelta(days=idx)
        day_str = day.isoformat()
        if ideal_span == 0:
            ideal = 0.0
        elif day >= ideal_end:
            ideal = 0.0
        else:
            elapsed = _working_days_before(chart_start, day, skip_weekends)
            ideal = round(initial_value * (1.0 - elapsed / ideal_span), 2)

        if day <= last_actual_day:
            cutoff = _end_of_day(day)
            if state and state.completed_at and day == _utc_date(state.completed_at):
                cutoff = max(cutoff, state.completed_at)
            rem = 0.0
            comp_total = 0.0
            for iid, events in timelines.items():
                if _is_in_sprint_at(events, cutoff):
                    done = _issue_completed_at(issues[iid], state_acts[iid], state_groups, cutoff)
                    if done:
                        comp_total += _issue_scope_weight(issues[iid], metric, estimates)
                    else:
                        rem += _issue_metric_value(issues[iid], metric, estimates, worklogs, cutoff, False)
            remaining_val = round(rem, 2)
            completed_today = round(max(comp_total - prev_completed_total, 0.0), 2)
            prev_completed_total = comp_total
            latest_remaining = remaining_val
        else:
            remaining_val = None
            completed_today = 0.0

        series.append(
            {
                "date": day_str,
                "ideal": ideal,
                "non_working": bool(skip_weekends and day.weekday() >= 5),
                "remaining": remaining_val,
                "completed_today": completed_today,
                "added_today": round(daily_added.get(day_str, 0.0), 2),
                "removed_today": round(daily_removed.get(day_str, 0.0), 2),
            }
        )

    return {
        "sprint": serialize_sprint(cycle),
        "metric": metric,
        "unit": "minutes" if metric == "time" else metric,
        "has_dates": True,
        "skip_weekends": skip_weekends,
        "initial_value": round(initial_value, 2),
        "completed_value": round(prev_completed_total, 2),
        "remaining_value": round(latest_remaining, 2),
        "series": series,
        "scope_changes": scope_changes,
    }


def get_velocity(project, limit=7):
    """Last N closed sprints: committed (at start) vs completed, for points and count."""
    now = timezone.now()
    closed_q = Q(archived_at__isnull=False) | Q(sprint_state__status=CLOSED)
    derived_q = Q(sprint_state__isnull=True) & Q(end_date__lt=now)
    cycles = list(
        Cycle.objects.filter(project_id=project.id).filter(closed_q | derived_q).select_related("sprint_state")
    )

    def end_key(cycle):
        state = _cycle_state(cycle)
        return (state.completed_at if state and state.completed_at else None) or cycle.end_date or cycle.created_at

    cycles.sort(key=end_key, reverse=True)
    selected = list(reversed(cycles[:limit]))
    if not selected:
        return {"limit": limit, "average_completed_points": 0.0, "average_completed_count": 0.0, "sprints": []}

    bundle = _load_cycle_bundle(project.id, selected, include_time=False)
    issues = bundle["issues"]
    state_groups = bundle["state_groups"]
    state_acts = bundle["state_acts"]

    results = []
    for cycle in selected:
        start_cutoff, end_cutoff, _, _, _ = _sprint_bounds(cycle, now)
        timelines = _collect_sprint_memberships(bundle, project.id, cycle, start_cutoff, end_cutoff)
        committed_pts, committed_cnt = 0.0, 0
        completed_pts, completed_cnt = 0.0, 0
        for iid, events in timelines.items():
            pts = issues[iid]["points"]
            if _is_in_sprint_at(events, start_cutoff):
                committed_cnt += 1
                committed_pts += pts
            if _is_in_sprint_at(events, end_cutoff) and _issue_completed_at(
                issues[iid], state_acts[iid], state_groups, end_cutoff
            ):
                completed_cnt += 1
                completed_pts += pts
        payload = serialize_sprint(cycle)
        payload.update(
            {
                "committed_points": round(committed_pts, 2),
                "completed_points": round(completed_pts, 2),
                "committed_count": committed_cnt,
                "completed_count": completed_cnt,
            }
        )
        results.append(payload)

    n = len(results)
    avg_pts = round(sum(r["completed_points"] for r in results) / n, 2)
    avg_cnt = round(sum(r["completed_count"] for r in results) / n, 2)
    return {
        "limit": limit,
        "average_completed_points": avg_pts,
        "average_completed_count": avg_cnt,
        "sprints": results,
    }


def _sprint_item_payload(project, issue, estimates, worklogs, added_after):
    orig, _ = estimates.get(issue["id"], (None, None))
    spent = worklogs[issue["id"]][1][-1] if issue["id"] in worklogs and worklogs[issue["id"]][1] else 0
    return {
        "id": str(issue["id"]),
        "key": f"{project.identifier}-{issue['sequence_id']}",
        "sequence_id": issue["sequence_id"],
        "title": issue["name"],
        "points": round(issue["points"], 2),
        "priority": issue["priority"],
        "state": {
            "id": str(issue["state_id"]) if issue["state_id"] else None,
            "name": issue["state__name"],
            "group": issue["state__group"],
            "color": issue["state__color"],
        },
        "original_minutes": orig,
        "spent_minutes": spent,
        "added_after_start": added_after,
        "completed_at": issue["completed_at"].isoformat() if issue["completed_at"] else None,
    }


def get_sprint_report(project, cycle):
    """Completed, not completed, removed during sprint, and added after start lists."""
    now = timezone.now()
    start_cutoff, end_cutoff, _, _, _ = _sprint_bounds(cycle, now)
    bundle = _load_cycle_bundle(project.id, [cycle], include_time=True)
    timelines = _collect_sprint_memberships(bundle, project.id, cycle, start_cutoff, end_cutoff)

    issues = bundle["issues"]
    state_groups = bundle["state_groups"]
    state_acts = bundle["state_acts"]
    estimates = bundle["estimates"]
    worklogs = bundle["worklogs"]

    completed, not_completed, removed, added_after_start = [], [], [], []
    committed_points, committed_count = 0.0, 0

    ordered_ids = sorted(timelines.keys(), key=lambda i: issues[i]["sequence_id"])
    for iid in ordered_ids:
        events = timelines[iid]
        issue = issues[iid]
        in_start = _is_in_sprint_at(events, start_cutoff)
        in_end = _is_in_sprint_at(events, end_cutoff)
        added_ts = next((ts for ts, k in events if k == "added" and start_cutoff < ts <= end_cutoff), None)
        removed_ts = next(
            (ts for ts, k in reversed(events) if k == "removed" and start_cutoff < ts <= end_cutoff), None
        )

        if in_start:
            committed_count += 1
            committed_points += issue["points"]

        row = _sprint_item_payload(project, issue, estimates, worklogs, added_ts is not None)
        if in_end:
            if _issue_completed_at(issue, state_acts[iid], state_groups, end_cutoff):
                completed.append(row)
                bucket = "completed"
            else:
                not_completed.append(row)
                bucket = "not_completed"
        elif removed_ts is not None:
            removed.append({**row, "removed_at": removed_ts.isoformat()})
            bucket = "removed"
        else:
            continue

        if added_ts is not None:
            added_after_start.append({**row, "added_at": added_ts.isoformat(), "outcome": bucket})

    completed_pts = sum(r["points"] for r in completed)
    not_completed_pts = sum(r["points"] for r in not_completed)
    total_final_pts = completed_pts + not_completed_pts
    completion_pct = round((completed_pts / total_final_pts) * 100, 1) if total_final_pts > 0 else (
        round((len(completed) / (len(completed) + len(not_completed))) * 100, 1)
        if (completed or not_completed)
        else 0.0
    )

    return {
        "sprint": serialize_sprint(cycle),
        "summary": {
            "committed_count": committed_count,
            "committed_points": round(committed_points, 2),
            "completed_count": len(completed),
            "completed_points": round(completed_pts, 2),
            "not_completed_count": len(not_completed),
            "not_completed_points": round(not_completed_pts, 2),
            "removed_count": len(removed),
            "removed_points": round(sum(r["points"] for r in removed), 2),
            "added_count": len(added_after_start),
            "added_points": round(sum(r["points"] for r in added_after_start), 2),
            "completion_rate": completion_pct,
        },
        "completed": completed,
        "not_completed": not_completed,
        "removed": removed,
        "added_after_start": added_after_start,
    }


def get_created_vs_resolved(project, days=30):
    """SQL-aggregated daily created vs resolved counts over the last N days."""
    end_date = _utc_date(timezone.now())
    start_date = end_date - timedelta(days=days - 1)
    start_dt = _start_of_day(start_date)
    end_dt = _end_of_day(end_date)

    base_qs = _valid_issues_qs(project.id)
    created_map = {
        row["day"]: row["count"]
        for row in base_qs.filter(created_at__gte=start_dt, created_at__lte=end_dt)
        .annotate(day=TruncDate("created_at", tzinfo=dt_timezone.utc))
        .values("day")
        .annotate(count=Count("id"))
    }
    resolved_map = {
        row["day"]: row["count"]
        for row in base_qs.filter(completed_at__isnull=False, completed_at__gte=start_dt, completed_at__lte=end_dt)
        .annotate(day=TruncDate("completed_at", tzinfo=dt_timezone.utc))
        .values("day")
        .annotate(count=Count("id"))
    }

    series = []
    cum_created = 0
    cum_resolved = 0
    for idx in range(days):
        day = start_date + timedelta(days=idx)
        c = created_map.get(day, 0)
        r = resolved_map.get(day, 0)
        cum_created += c
        cum_resolved += r
        series.append(
            {
                "date": day.isoformat(),
                "created": c,
                "resolved": r,
                "cumulative_created": cum_created,
                "cumulative_resolved": cum_resolved,
            }
        )

    return {
        "days": days,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "total_created": cum_created,
        "total_resolved": cum_resolved,
        "series": series,
    }


def get_cumulative_flow(project, days=30):
    """Counts per state group per day over the last N days using O(1) SQL queries."""
    end_date = _utc_date(timezone.now())
    start_date = end_date - timedelta(days=days - 1)
    start_dt = _start_of_day(start_date)
    end_dt = _end_of_day(end_date)

    base_qs = _valid_issues_qs(project.id)
    counts = {g: 0 for g in STATE_GROUPS}
    for row in base_qs.values("state__group").annotate(total=Count("id")):
        group = row["state__group"]
        if group in counts:
            counts[group] = row["total"]

    state_groups = dict(State.objects.filter(project_id=project.id).values_list("id", "group"))
    created_by_day = defaultdict(list)
    tracked_group = {}
    for iid, created_at, group in base_qs.filter(created_at__gte=start_dt, created_at__lte=end_dt).values_list(
        "id", "created_at", "state__group"
    ):
        created_by_day[_utc_date(created_at)].append(iid)
        if group in counts:
            tracked_group[iid] = group

    acts_by_day = defaultdict(list)
    seen_state_act = set()
    for iid, created_at, old_id, new_id in (
        IssueActivity.objects.filter(
            project_id=project.id, field="state", created_at__gte=start_dt, created_at__lte=end_dt, issue__in=base_qs
        )
        .order_by("created_at", "id")
        .values_list("issue_id", "created_at", "old_identifier", "new_identifier")
    ):
        seen_state_act.add(iid)
        acts_by_day[_utc_date(created_at)].append((iid, state_groups.get(old_id), state_groups.get(new_id)))

    # Fallback for completed issues without state IssueActivity rows in this window
    for iid, created_at, completed_at in base_qs.filter(
        completed_at__isnull=False, completed_at__gte=start_dt, completed_at__lte=end_dt, state__group="completed"
    ).values_list("id", "created_at", "completed_at"):
        if iid not in seen_state_act and _utc_date(completed_at) > _utc_date(created_at):
            acts_by_day[_utc_date(completed_at)].append((iid, "started", "completed"))

    snapshots = []
    for offset in range(days - 1, -1, -1):
        day = start_date + timedelta(days=offset)
        snapshots.append({"date": day.isoformat(), **{g: max(counts[g], 0) for g in STATE_GROUPS}})

        for iid, old_g, new_g in reversed(acts_by_day.get(day, [])):
            if old_g in counts and new_g in counts and old_g != new_g:
                counts[new_g] -= 1
                counts[old_g] += 1
                tracked_group[iid] = old_g

        for iid in created_by_day.get(day, []):
            g = tracked_group.get(iid)
            if g in counts:
                counts[g] -= 1

    snapshots.reverse()
    return {
        "days": days,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "groups": list(STATE_GROUPS),
        "series": snapshots,
    }


def get_control_chart(project, days=60):
    """Cycle time (first move to a started state, or creation, until resolution) of items resolved in the window."""
    end_dt = timezone.now()
    start_dt = end_dt - timedelta(days=days)
    rows = list(
        _valid_issues_qs(project.id)
        .filter(completed_at__isnull=False, completed_at__gte=start_dt, completed_at__lte=end_dt)
        .values("id", "sequence_id", "name", "created_at", "completed_at")
    )
    ids = [r["id"] for r in rows]
    started_group = set(State.objects.filter(project_id=project.id, group="started").values_list("id", flat=True))
    first_started = {}
    if ids:
        for iid, created_at, new_id in (
            IssueActivity.objects.filter(project_id=project.id, field="state", issue_id__in=ids)
            .order_by("created_at", "id")
            .values_list("issue_id", "created_at", "new_identifier")
        ):
            if new_id in started_group and iid not in first_started:
                first_started[iid] = created_at
    points = []
    for r in rows:
        begin = first_started.get(r["id"]) or r["created_at"]
        hours = max((r["completed_at"] - begin).total_seconds() / 3600.0, 0.0)
        points.append(
            {
                "issue_id": str(r["id"]),
                "issue_key": f"{project.identifier}-{r['sequence_id']}",
                "issue_name": r["name"],
                "resolved_at": r["completed_at"].isoformat(),
                "days": round(hours / 24.0, 2),
            }
        )
    points.sort(key=lambda p: p["resolved_at"])
    values = sorted(p["days"] for p in points)

    def pct(q):
        if not values:
            return 0.0
        return values[min(len(values) - 1, int(round(q * (len(values) - 1))))]

    mean = round(sum(values) / len(values), 2) if values else 0.0
    return {
        "days": days,
        "count": len(points),
        "average_days": mean,
        "median_days": pct(0.5),
        "p85_days": pct(0.85),
        "points": points,
    }


def _status_spans(created_at, current_state, changes, now):
    """[(state key, seconds)] from creation; the last entry is the time in the current status until `now`.

    `changes` is [(when, old_key, new_key)] ordered by time. The status before the first change is that change's
    "old" side, or the current status when nothing is recorded.
    """
    spans = []
    cursor = created_at
    state = (changes[0][1] if changes else None) or current_state
    for when, _old, new in changes:
        when = max(when, cursor)
        if state is not None:
            spans.append((state, (when - cursor).total_seconds()))
        state, cursor = new, when
    if state is not None:
        spans.append((state, max((now - cursor).total_seconds(), 0.0)))
    return spans


def get_time_in_status(project, sprint=None, issue_type=None, issue_id=None, now=None):
    """Per item and per status: how long each item sat in each status.

    Built from IssueActivity state changes (the Jira import writes its status history as the same rows). Time in the
    item's *current* status runs until now, except in completed/cancelled statuses (nothing is waiting there).
    Average and median are per item that was ever in the status.
    """
    now = now or timezone.now()
    qs = _valid_issues_qs(project.id)
    if issue_id:
        qs = qs.filter(pk=issue_id)
    if sprint is not None:
        qs = qs.filter(id__in=CycleIssue.objects.filter(cycle=sprint, deleted_at__isnull=True).values("issue_id"))
    if issue_type:
        qs = qs.filter(type_id=issue_type)
    rows = list(qs.values("id", "sequence_id", "name", "created_at", "state_id", "type_id", "type__name"))
    ids = [r["id"] for r in rows]
    info = {
        str(s.id): {"id": str(s.id), "name": s.name, "group": s.group, "color": s.color, "sequence": s.sequence}
        for s in State.objects.filter(project_id=project.id)
    }
    by_name = {v["name"].lower(): k for k, v in info.items()}

    def key_for(identifier, label):
        if identifier and str(identifier) in info:
            return str(identifier)
        if label:
            if label.lower() in by_name:
                return by_name[label.lower()]
            info[label] = {"id": label, "name": label, "group": "started", "color": "#8993A4", "sequence": 99999}
            by_name[label.lower()] = label
            return label
        return None

    changes = defaultdict(list)
    if ids:
        for iid, when, old_id, new_id, old_v, new_v in (
            IssueActivity.objects.filter(project_id=project.id, field="state", issue_id__in=ids)
            .order_by("created_at", "id")
            .values_list("issue_id", "created_at", "old_identifier", "new_identifier", "old_value", "new_value")
        ):
            changes[iid].append((when, key_for(old_id, old_v), key_for(new_id, new_v)))
    items = []
    type_names = {}
    for r in rows:
        current = str(r["state_id"]) if r["state_id"] else None
        spans = _status_spans(r["created_at"], current, changes.get(r["id"], []), now)
        if spans and info.get(spans[-1][0], {}).get("group") in ("completed", "cancelled"):
            spans[-1] = (spans[-1][0], 0.0)
        per = defaultdict(float)
        for key, secs in spans:
            per[key] += secs
        if r["type_id"]:
            type_names[str(r["type_id"])] = r["type__name"]
        items.append(
            {
                "issue_id": str(r["id"]),
                "issue_key": f"{project.identifier}-{r['sequence_id']}",
                "issue_name": r["name"],
                "type_id": str(r["type_id"]) if r["type_id"] else None,
                "current_state": current,
                "statuses": {k: round(v) for k, v in per.items()},
            }
        )
    statuses = []
    for key, st in info.items():
        values = sorted(i["statuses"][key] for i in items if i["statuses"].get(key, 0) > 0)
        if not values:
            continue
        mid = len(values) // 2
        median = values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2
        statuses.append(
            {
                **st,
                "items": len(values),
                "total_seconds": sum(values),
                "average_seconds": round(sum(values) / len(values)),
                "median_seconds": round(median),
            }
        )
    statuses.sort(key=lambda s: (s["sequence"], s["name"]))
    items.sort(key=lambda i: -sum(i["statuses"].values()))
    return {
        "count": len(items),
        "statuses": statuses,
        "types": [{"id": k, "name": v} for k, v in sorted(type_names.items(), key=lambda kv: kv[1])],
        "items": items,
    }
