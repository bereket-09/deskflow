# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Django imports
from django.db.models import Q, Sum

# Module imports
from plane.timetracking.models import IssueEstimate, WorkLog


def issue_summary(issue):
    """Original, remaining and spent time for one work item, in minutes."""
    totals = WorkLog.objects.filter(issue=issue).aggregate(
        spent_m=Sum("minutes"), billable_m=Sum("minutes", filter=Q(billable=True))
    )
    spent = totals["spent_m"] or 0
    estimate = IssueEstimate.objects.filter(issue=issue).first()
    original = estimate.original_minutes if estimate else None
    if estimate and estimate.remaining_minutes is not None:
        remaining = estimate.remaining_minutes
    elif original is not None:
        remaining = max(original - spent, 0)
    else:
        remaining = None
    return {
        "original_minutes": original,
        "remaining_minutes": remaining,
        "spent_minutes": spent,
        "billable_minutes": totals["billable_m"] or 0,
        "log_count": WorkLog.objects.filter(issue=issue).count(),
    }


def adjust_remaining(issue, logged_minutes, new_remaining=None):
    """After logging time: set remaining when given, otherwise reduce a stored remaining (Jira's "auto")."""
    estimate = IssueEstimate.objects.filter(issue=issue).first()
    if new_remaining is not None:
        if estimate is None:
            estimate = IssueEstimate(issue=issue, project_id=issue.project_id)
        estimate.remaining_minutes = new_remaining
        estimate.save()
    elif estimate and estimate.remaining_minutes is not None:
        estimate.remaining_minutes = max(estimate.remaining_minutes - logged_minutes, 0)
        estimate.save(update_fields=["remaining_minutes", "updated_at"])
