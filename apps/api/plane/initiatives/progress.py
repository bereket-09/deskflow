# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Initiative progress: done vs total over all work items under linked epics and linked projects."""

from django.db.models import Count, Q

from plane.db.models import Issue
from plane.workitems.rollups import DONE_GROUPS, descendants

GROUPS = ("backlog", "unstarted", "started", "completed", "cancelled")


def _summary(counts):
    by_group = {g: 0 for g in GROUPS}
    for group, n in counts.items():
        by_group[group or "backlog"] = by_group.get(group or "backlog", 0) + n
    total = sum(by_group.values())
    done = sum(by_group[g] for g in DONE_GROUPS)
    return {
        "total": total,
        "done": done,
        "by_group": by_group,
        "progress": round(100 * done / total) if total else 0,
    }


def _count(qs):
    return {row["state__group"]: row["n"] for row in qs.values("state__group").annotate(n=Count("id"))}


def project_scope(project_ids):
    """Work items of whole projects; epics themselves are containers, so they do not count."""
    return Issue.issue_objects.filter(project_id__in=project_ids).exclude(type__is_epic=True)


def epic_summaries(epic_ids):
    """{epic_id: summary} — each epic's progress counts every item under it (epic → story → sub-task)."""
    epic_ids = list(epic_ids)
    tree = descendants(epic_ids)
    all_ids = {i for ids in tree.values() for i in ids}
    groups = dict(Issue.issue_objects.filter(id__in=all_ids).values_list("id", "state__group")) if all_ids else {}
    out = {}
    for eid in epic_ids:
        counts = {}
        for iid in tree[eid]:
            if iid in groups:
                counts[groups[iid]] = counts.get(groups[iid], 0) + 1
        out[eid] = _summary(counts)
    return out


def project_summaries(project_ids):
    project_ids = list(project_ids)
    counts = {pid: {} for pid in project_ids}
    rows = project_scope(project_ids).values("project_id", "state__group").annotate(n=Count("id"))
    for row in rows:
        counts[row["project_id"]][row["state__group"]] = row["n"]
    return {pid: _summary(c) for pid, c in counts.items()}


def initiative_summary(epic_ids, project_ids):
    """Overall roll-up; an item reachable through both an epic and a project is counted once."""
    epic_ids, project_ids = list(epic_ids), list(project_ids)
    tree = descendants(epic_ids)
    under_epics = {i for ids in tree.values() for i in ids}
    query = Q(id__in=under_epics)
    if project_ids:
        query |= Q(project_id__in=project_ids) & ~Q(type__is_epic=True)
    if not under_epics and not project_ids:
        return _summary({})
    return _summary(_count(Issue.issue_objects.filter(query)))
