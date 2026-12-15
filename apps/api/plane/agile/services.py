# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Sprint logic: status derivation, section querysets, ranking and carry-over."""

# Python imports
import re

# Django imports
from django.db import transaction
from django.db.models import Count, Exists, Max, OuterRef, Q, Sum
from django.utils import timezone

# Module imports
from plane.agile.models import ACTIVE, CLOSED, PLANNED, SprintState
from plane.db.models import Cycle, CycleIssue, Issue
from plane.workitems.activity import record_activity

DONE_GROUPS = ("completed", "cancelled")
BACKLOG = "backlog"
STEP = 10000.0
MIN_GAP = 1e-4


def derive_status(cycle, state=None, now=None):
    """Stored sprint state wins. Otherwise derive from archive flag and dates."""
    now = now or timezone.now()
    if cycle.archived_at is not None:
        return CLOSED
    if state is not None:
        return state.status
    if cycle.end_date and cycle.end_date < now:
        return CLOSED
    if cycle.start_date and cycle.start_date <= now and (cycle.end_date is None or now <= cycle.end_date):
        return ACTIVE
    return PLANNED


def cycle_state(cycle):
    return getattr(cycle, "sprint_state", None)


def status_of(cycle):
    return derive_status(cycle, cycle_state(cycle))


def open_cycles(project_id):
    """Planned and active sprints of a project, active first, then by start date and manual order."""
    cycles = list(Cycle.objects.filter(project_id=project_id, archived_at__isnull=True).select_related("sprint_state"))
    now = timezone.now()
    rows = [(c, derive_status(c, cycle_state(c), now)) for c in cycles]
    rows = [(c, s) for c, s in rows if s != CLOSED]
    far = timezone.now().replace(year=9999)
    rows.sort(key=lambda r: (r[1] != ACTIVE, r[0].start_date or far, r[0].sort_order, r[0].created_at))
    return rows


def valid_issues(project_id):
    """Work items that belong on a backlog: no drafts, archived items, triage items or epics."""
    return Issue.issue_objects.filter(project_id=project_id).exclude(type__is_epic=True)


def sprint_items(project_id, cycle_id):
    return valid_issues(project_id).filter(issue_cycle__cycle_id=cycle_id, issue_cycle__deleted_at__isnull=True)


def backlog_items(project_id, open_ids):
    """Open work items in no planned or active sprint (finished work is hidden, as in Jira)."""
    in_open = CycleIssue.objects.filter(issue_id=OuterRef("pk"), cycle_id__in=list(open_ids))
    return (
        valid_issues(project_id).exclude(Exists(in_open)).exclude(state__group__in=DONE_GROUPS)
    )


def section_items(project_id, target):
    """target is a cycle id or the string 'backlog'."""
    if target == BACKLOG:
        return backlog_items(project_id, [c.id for c, _ in open_cycles(project_id)])
    return sprint_items(project_id, target)


def sprint_stats(project_id, cycle_ids):
    """Per sprint item totals in one pass: count, done, story points."""
    stats = {cid: {"issue_count": 0, "done_count": 0, "estimate_total": 0.0} for cid in cycle_ids}
    if not cycle_ids:
        return stats
    valid = valid_issues(project_id)
    rows = CycleIssue.objects.filter(cycle_id__in=cycle_ids, issue__in=valid).values_list(
        "cycle_id", "issue__state__group", "issue__estimate_point__value"
    )
    for cycle_id, group, point in rows:
        row = stats[cycle_id]
        row["issue_count"] += 1
        if group in DONE_GROUPS:
            row["done_count"] += 1
        try:
            row["estimate_total"] += float(point)
        except (TypeError, ValueError):
            pass
    return stats


def category_of(group):
    """Status category used for the estimate chips: todo, in_progress or done."""
    if group in DONE_GROUPS:
        return "done"
    return "in_progress" if group == "started" else "todo"


def sprint_time_totals(project_id, cycle_ids):
    """{cycle_id: {"todo", "in_progress", "done"}} original estimate minutes, plus {cycle_id: [assignee ids]}.
    Two queries for all sprints."""
    from plane.db.models import IssueAssignee
    from plane.timetracking.models import IssueEstimate

    totals = {cid: {"todo": 0, "in_progress": 0, "done": 0} for cid in cycle_ids}
    people = {cid: [] for cid in cycle_ids}
    if not cycle_ids:
        return totals, people
    valid = valid_issues(project_id)
    rows = (
        IssueEstimate.objects.filter(
            issue__in=valid,
            issue__issue_cycle__cycle_id__in=cycle_ids,
            issue__issue_cycle__deleted_at__isnull=True,
        )
        .values("issue__issue_cycle__cycle_id", "issue__state__group")
        .annotate(total=Sum("original_minutes"))
        .values_list("issue__issue_cycle__cycle_id", "issue__state__group", "total")
    )
    for cycle_id, group, total in rows:
        totals[cycle_id][category_of(group)] += total or 0
    seen = set()
    assigned = (
        IssueAssignee.objects.filter(
            issue__in=valid,
            issue__issue_cycle__cycle_id__in=cycle_ids,
            issue__issue_cycle__deleted_at__isnull=True,
            deleted_at__isnull=True,
        )
        .order_by("created_at")
        .values_list("issue__issue_cycle__cycle_id", "assignee_id")
    )
    for cycle_id, user_id in assigned:
        if (cycle_id, user_id) not in seen:
            seen.add((cycle_id, user_id))
            people[cycle_id].append(str(user_id))
    return totals, people


EPIC_PALETTE = ["#904EE2", "#4BADE8", "#36B37E", "#FF991F", "#E5493A", "#00B8D9", "#6554C0", "#FF5630"]


def epics_for(project, issue_ids):
    """{issue_id: {id, key, name, color}} for items under an epic. Colours match the Epics page:
    the epic's own colour, else the palette slot of its rank among the open epics."""
    from plane.workitems.models import IssueExtra
    from plane.workitems.rollups import epic_of

    links = epic_of(list(issue_ids))
    if not links:
        return {}
    epics = {
        e["id"]: e
        for e in Issue.issue_objects.filter(id__in=set(links.values())).values("id", "sequence_id", "name")
    }
    colors = dict(IssueExtra.objects.filter(issue_id__in=epics.keys()).values_list("issue_id", "color"))
    missing = [i for i in epics if not colors.get(i)]
    slot = {}
    if missing:
        open_ids = (
            Issue.issue_objects.filter(project=project, type__is_epic=True)
            .exclude(state__group__in=DONE_GROUPS)
            .order_by("sort_order", "sequence_id")
            .values_list("id", flat=True)
        )
        slot = {pk: n for n, pk in enumerate(open_ids)}
    out = {}
    for issue_id, epic_id in links.items():
        epic = epics.get(epic_id)
        if epic is None:
            continue
        color = colors.get(epic_id) or EPIC_PALETTE[slot.get(epic_id, 0) % len(EPIC_PALETTE)]
        out[issue_id] = {
            "id": str(epic_id),
            "key": f"{project.identifier}-{epic['sequence_id']}",
            "name": epic["name"],
            "color": color,
        }
    return out


def time_for(issue_ids):
    """{issue_id: {original_minutes, remaining_minutes, spent_minutes}}, two queries."""
    from plane.timetracking.models import IssueEstimate, WorkLog

    ids = list(issue_ids)
    estimates = {
        i: (o, r)
        for i, o, r in IssueEstimate.objects.filter(issue_id__in=ids).values_list(
            "issue_id", "original_minutes", "remaining_minutes"
        )
    }
    spent = dict(
        WorkLog.objects.filter(issue_id__in=ids).values("issue_id").annotate(m=Sum("minutes")).values_list("issue_id", "m")
    )
    out = {}
    for i in ids:
        original, remaining = estimates.get(i, (None, None))
        logged = spent.get(i) or 0
        if remaining is None and original is not None:
            remaining = max(original - logged, 0)  # same fallback as the detail page
        out[i] = {"original_minutes": original, "remaining_minutes": remaining, "spent_minutes": logged}
    return out


def next_sprint_name(project):
    numbers = []
    names = Cycle.objects.filter(project=project).values_list("name", flat=True)
    for name in names:
        match = re.search(r"Sprint (\d+)\s*$", name or "")
        if match:
            numbers.append(int(match.group(1)))
    n = (max(numbers) + 1) if numbers else (len(names) + 1)
    return f"{project.identifier} Sprint {n}"


def create_sprint(project, user, name=None, start_date=None, end_date=None, goal=""):
    cycle = Cycle.objects.create(
        project=project,
        workspace=project.workspace,
        name=(name or "").strip() or next_sprint_name(project),
        start_date=start_date,
        end_date=end_date,
        owned_by=user,
    )
    # Cycle.save puts new cycles first; sprints queue up at the end like Jira
    last = Cycle.objects.filter(project=project).exclude(pk=cycle.pk).aggregate(m=Max("sort_order"))["m"]
    Cycle.objects.filter(pk=cycle.pk).update(sort_order=(last if last is not None else 0) + STEP)
    SprintState.objects.create(cycle=cycle, project=project, workspace=project.workspace, status=PLANNED, goal=goal)
    cycle.refresh_from_db()
    return cycle


def ensure_state(cycle):
    state = cycle_state(cycle)
    if state is None:
        state = SprintState.objects.create(
            cycle=cycle, project_id=cycle.project_id, workspace_id=cycle.workspace_id, status=status_of(cycle)
        )
    return state


def record_sprint_change(issue_id, actor, old, new):
    """History row for an item leaving, joining or switching sprint. old/new are cycles or None."""
    if old is not None and new is not None and old.id == new.id:
        return
    issue = Issue.objects.filter(pk=issue_id).first()
    if issue is None:
        return
    verb = "updated" if old and new else ("created" if new else "deleted")
    record_activity(
        issue,
        actor,
        "sprint",
        old.name if old else "",
        new.name if new else "",
        verb=verb,
        comment=f"moved to {new.name}" if new else f"removed from {old.name}",
        old_identifier=old.id if old else None,
        new_identifier=new.id if new else None,
    )


def rank_positions(ids, ordered, anchor_id, position):
    """New sort_order values for ids dropped before/after anchor in the ordered [(id, sort_order)] list.

    Returns {issue_id: sort_order}, plus extra renumbered neighbours when the gap is too small."""
    rest = [(i, s) for i, s in ordered if i not in set(ids)]
    index = len(rest)
    if anchor_id is not None:
        for n, (i, _) in enumerate(rest):
            if i == anchor_id:
                index = n if position == "before" else n + 1
                break
    lo = rest[index - 1][1] if index > 0 else None
    hi = rest[index][1] if index < len(rest) else None
    n = len(ids)
    if lo is not None and hi is not None:
        if hi - lo >= MIN_GAP * (n + 1):
            return {ids[k]: lo + (hi - lo) * (k + 1) / (n + 1) for k in range(n)}
        # Gap exhausted: renumber the whole section
        order = [i for i, _ in rest[:index]] + list(ids) + [i for i, _ in rest[index:]]
        return {i: STEP * (k + 1) for k, i in enumerate(order)}
    if lo is not None:
        return {ids[k]: lo + STEP * (k + 1) for k in range(n)}
    if hi is not None:
        return {ids[k]: hi - STEP * (n - k) for k in range(n)}
    return {ids[k]: STEP * (k + 1) for k in range(n)}


@transaction.atomic
def move_items(project, issue_ids, to, before_id=None, after_id=None, actor=None):
    """Move work items into a sprint or the backlog and rank them. Returns the moved ids in order."""
    issues = {i.id: i for i in valid_issues(project.id).filter(id__in=issue_ids)}
    ids = [i for i in issue_ids if i in issues]
    if not ids:
        return []
    open_cycle_list = {c.id: c for c, _ in open_cycles(project.id)}
    open_ids = list(open_cycle_list)
    previous = dict(
        CycleIssue.objects.filter(issue_id__in=ids, cycle_id__in=open_ids).values_list("issue_id", "cycle_id")
    )
    target_cycle = open_cycle_list.get(to) if to != BACKLOG else None
    for issue_id in ids:
        record_sprint_change(issue_id, actor, open_cycle_list.get(previous.get(issue_id)), target_cycle)
    if to != BACKLOG:
        CycleIssue.objects.filter(issue_id__in=ids, cycle_id__in=open_ids).exclude(cycle_id=to).delete()
        have = set(CycleIssue.objects.filter(cycle_id=to, issue_id__in=ids).values_list("issue_id", flat=True))
        CycleIssue.objects.bulk_create(
            [
                CycleIssue(issue_id=i, cycle_id=to, project_id=project.id, workspace_id=project.workspace_id)
                for i in ids
                if i not in have
            ]
        )
    else:
        CycleIssue.objects.filter(issue_id__in=ids, cycle_id__in=open_ids).delete()
    target = section_items(project.id, to).exclude(id__in=ids)
    ordered = list(target.order_by("sort_order", "sequence_id").values_list("id", "sort_order"))
    anchor, position = (before_id, "before") if before_id else (after_id, "after")
    values = rank_positions(ids, ordered, anchor if anchor in {i for i, _ in ordered} else None, position)
    now = timezone.now()
    changed = []
    for issue_id, sort_order in values.items():
        obj = issues.get(issue_id)
        if obj is not None:
            obj.sort_order = sort_order
            obj.updated_at = now
            changed.append(obj)
    # Neighbours renumbered when the gap ran out
    extra_ids = [i for i in values if i not in issues]
    if extra_ids:
        for obj in Issue.objects.filter(id__in=extra_ids):
            obj.sort_order = values[obj.id]
            obj.updated_at = now
            changed.append(obj)
    Issue.objects.bulk_update(changed, ["sort_order", "updated_at"])
    return ids


@transaction.atomic
def complete_sprint(cycle, user, move_open_to):
    """Close a sprint; not-done items go to another sprint, a new sprint or back to the backlog."""
    project = cycle.project
    state = ensure_state(cycle)
    open_rows = list(
        CycleIssue.objects.filter(cycle=cycle, issue__in=valid_issues(project.id))
        .exclude(issue__state__group__in=DONE_GROUPS)
        .select_related("issue")
    )
    target = None
    if move_open_to == "new":
        target = create_sprint(project, user)
    elif move_open_to not in (None, "", BACKLOG):
        target = next((c for c, _ in open_cycles(project.id) if str(c.id) == str(move_open_to) and c.id != cycle.id), None)
        if target is None:
            raise ValueError("The target sprint is not an open sprint of this project.")
    if open_rows:
        ids = [r.issue_id for r in open_rows]
        for issue_id in ids:
            record_sprint_change(issue_id, user, cycle, target)
        if target is not None:
            already = set(CycleIssue.objects.filter(cycle=target, issue_id__in=ids).values_list("issue_id", flat=True))
            CycleIssue.objects.filter(cycle=cycle, issue_id__in=already).delete()
            CycleIssue.objects.filter(cycle=cycle, issue_id__in=[i for i in ids if i not in already]).update(
                cycle=target, updated_at=timezone.now()
            )
        else:
            CycleIssue.objects.filter(cycle=cycle, issue_id__in=ids).delete()
    now = timezone.now()
    state.status = CLOSED
    state.completed_at = now
    state.completed_by = user
    state.carried_over_to = target
    state.carried_over_count = len(open_rows)
    state.save()
    return target, len(open_rows)


def completed_sprints(project_id):
    now = timezone.now()
    closed = Q(archived_at__isnull=False) | Q(sprint_state__status=CLOSED)
    derived = Q(sprint_state__isnull=True) & Q(end_date__lt=now)
    return (
        Cycle.objects.filter(project_id=project_id)
        .filter(closed | derived)
        .select_related("sprint_state")
        .order_by("-end_date", "-created_at")
    )
