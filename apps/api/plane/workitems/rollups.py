# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Epic and parent roll-ups, as Jira's Σ fields and epic progress: children by status category,
story points and time (estimate, logged, remaining) summed over the whole subtree."""

from django.db.models import Q, Sum

from plane.db.models import Issue
from plane.timetracking.models import IssueEstimate, WorkLog
from plane.workitems.models import IssueExtra

DONE_GROUPS = ("completed", "cancelled")
MAX_DEPTH = 3  # epic → story → sub-task (and one spare level)


def _points(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def descendants(root_ids):
    """{root_id: [descendant ids]} for up to MAX_DEPTH levels, one query per level."""
    result = {rid: [] for rid in root_ids}
    owner = {rid: rid for rid in root_ids}
    frontier = list(root_ids)
    for _ in range(MAX_DEPTH):
        if not frontier:
            break
        rows = list(Issue.issue_objects.filter(parent_id__in=frontier).values_list("id", "parent_id"))
        frontier = []
        for child, parent in rows:
            root = owner.get(parent)
            if root is None or child in owner:
                continue
            owner[child] = root
            result[root].append(child)
            frontier.append(child)
    return result


def rollups(root_ids):
    """Roll-up per root id. Children are the direct children; totals cover the whole subtree."""
    root_ids = list(root_ids)
    tree = descendants(root_ids)
    all_ids = {i for ids in tree.values() for i in ids}
    if not all_ids:
        return {rid: _empty() for rid in root_ids}

    issues = {
        row["id"]: row
        for row in Issue.issue_objects.filter(id__in=all_ids).values(
            "id", "parent_id", "state__group", "estimate_point__value"
        )
    }
    estimates = dict(IssueEstimate.objects.filter(issue_id__in=all_ids).values_list("issue_id", "original_minutes"))
    remaining = dict(IssueEstimate.objects.filter(issue_id__in=all_ids).values_list("issue_id", "remaining_minutes"))
    logged = dict(
        WorkLog.objects.filter(issue_id__in=all_ids)
        .values("issue_id")
        .annotate(m=Sum("minutes"))
        .values_list("issue_id", "m")
    )

    out = {}
    for rid in root_ids:
        r = _empty()
        for iid in tree[rid]:
            row = issues.get(iid)
            if row is None:
                continue
            group = row["state__group"] or "backlog"
            direct = row["parent_id"] == rid
            if direct:
                r["children"]["total"] += 1
                key = "done" if group in DONE_GROUPS else "in_progress" if group == "started" else "todo"
                r["children"][key] += 1
            pts = _points(row["estimate_point__value"])
            r["points"]["total"] += pts
            if group in DONE_GROUPS:
                r["points"]["done"] += pts
            est = estimates.get(iid) or 0
            spent = logged.get(iid) or 0
            r["time"]["original_minutes"] += est
            r["time"]["spent_minutes"] += spent
            rem = remaining.get(iid)
            r["time"]["remaining_minutes"] += rem if rem is not None else max(est - spent, 0)
        total = r["children"]["total"]
        r["progress"] = round(100 * r["children"]["done"] / total) if total else 0
        out[rid] = r
    return out


def _empty():
    return {
        "children": {"total": 0, "todo": 0, "in_progress": 0, "done": 0},
        "points": {"total": 0.0, "done": 0.0},
        "time": {"original_minutes": 0, "spent_minutes": 0, "remaining_minutes": 0},
        "progress": 0,
    }


def epic_rows(project, include_done=False):
    """Epics of a project with colour, dates, state and roll-up, ordered like Jira's epic panel (rank)."""
    qs = Issue.issue_objects.filter(project=project, type__is_epic=True).select_related("state")
    if not include_done:
        qs = qs.exclude(state__group__in=DONE_GROUPS)
    epics = list(qs.order_by("sort_order", "sequence_id"))
    colors = dict(IssueExtra.objects.filter(issue__in=epics).values_list("issue_id", "color"))
    ups = rollups([e.id for e in epics])
    palette = ["#904EE2", "#4BADE8", "#36B37E", "#FF991F", "#E5493A", "#00B8D9", "#6554C0", "#FF5630"]
    rows = []
    for index, e in enumerate(epics):
        rows.append(
            {
                "id": str(e.id),
                "key": f"{project.identifier}-{e.sequence_id}",
                "sequence_id": e.sequence_id,
                "name": e.name,
                "color": colors.get(e.id) or palette[index % len(palette)],
                "state": {"id": str(e.state_id), "name": e.state.name, "group": e.state.group, "color": e.state.color}
                if e.state_id
                else None,
                "start_date": e.start_date.isoformat() if e.start_date else None,
                "target_date": e.target_date.isoformat() if e.target_date else None,
                "assignee_ids": [],
                "rollup": ups[e.id],
            }
        )
    return rows


def epic_of(issue_ids):
    """{issue_id: epic_id} for items whose parent or grandparent is an epic (Jira 'Epic Link')."""
    rows = Issue.issue_objects.filter(id__in=issue_ids).values(
        "id",
        "type__is_epic",
        "parent_id",
        "parent__type__is_epic",
        "parent__parent_id",
        "parent__parent__type__is_epic",
    )
    out = {}
    for r in rows:
        if r["parent__type__is_epic"]:
            out[r["id"]] = r["parent_id"]
        elif r["parent__parent__type__is_epic"]:
            out[r["id"]] = r["parent__parent_id"]
    return out


def epic_q(epic_ids):
    """Items under these epics (children and grandchildren), for filters."""
    return Q(parent_id__in=epic_ids) | Q(parent__parent_id__in=epic_ids)


def epic_children(project, epic_id):
    """Direct children of an epic, for the epics timeline (key, type, state, dates, assignees, progress)."""
    from plane.db.models import IssueAssignee

    children = list(
        Issue.issue_objects.filter(project=project, parent_id=epic_id)
        .select_related("state", "type")
        .order_by("sort_order", "sequence_id")
    )
    ids = [c.id for c in children]
    assignees = {}
    for issue_id, user_id in IssueAssignee.objects.filter(issue_id__in=ids, deleted_at__isnull=True).values_list(
        "issue_id", "assignee_id"
    ):
        assignees.setdefault(issue_id, []).append(str(user_id))
    ups = rollups(ids) if ids else {}
    return [
        {
            "id": str(c.id),
            "key": f"{project.identifier}-{c.sequence_id}",
            "name": c.name,
            "type_id": str(c.type_id) if c.type_id else None,
            "state": {"id": str(c.state_id), "name": c.state.name, "group": c.state.group, "color": c.state.color}
            if c.state_id
            else None,
            "start_date": c.start_date.isoformat() if c.start_date else None,
            "target_date": c.target_date.isoformat() if c.target_date else None,
            "assignee_ids": assignees.get(c.id, []),
            "rollup": ups.get(c.id),
        }
        for c in children
    ]
