# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Checklist progress and mandatory-item checks."""

from django.db.models import Count, Q

from plane.checklists.models import ChecklistItem


def _issue_id(issue):
    return issue.id if hasattr(issue, "id") else issue


def progress(issue):
    """Return {"done": int, "total": int} for a single work item."""
    row = ChecklistItem.objects.filter(
        issue_id=_issue_id(issue),
        checklist__deleted_at__isnull=True,
    ).aggregate(
        total=Count("id"),
        done=Count("id", filter=Q(is_checked=True)),
    )
    return {"done": row["done"] or 0, "total": row["total"] or 0}


def incomplete_mandatory(issue):
    """Return the count of unchecked mandatory checklist items on a work item."""
    return ChecklistItem.objects.filter(
        issue_id=_issue_id(issue),
        checklist__deleted_at__isnull=True,
        is_mandatory=True,
        is_checked=False,
    ).count()


def bulk_progress(issue_ids=None, project_id=None):
    """Return {issue_id_str: {"done": int, "total": int}} in a single query."""
    qs = ChecklistItem.objects.filter(
        checklist__deleted_at__isnull=True,
        issue__deleted_at__isnull=True,
    )
    if project_id is not None:
        qs = qs.filter(project_id=project_id)

    normalized_ids = None
    if issue_ids is not None:
        normalized_ids = [str(iid) for iid in issue_ids if iid]
        if not normalized_ids:
            return {}
        qs = qs.filter(issue_id__in=normalized_ids)

    rows = qs.values("issue_id").annotate(
        total=Count("id"),
        done=Count("id", filter=Q(is_checked=True)),
    )
    result = {str(r["issue_id"]): {"done": r["done"], "total": r["total"]} for r in rows}
    if normalized_ids is not None:
        for iid in normalized_ids:
            result.setdefault(iid, {"done": 0, "total": 0})
    return result
