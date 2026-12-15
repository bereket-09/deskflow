# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Planning: dependency lags, milestone flags and named date baselines for the timeline."""

from django.db import models
from django.db.models import Q

from plane.db.models.project import ProjectBaseModel


class DependencyLag(ProjectBaseModel):
    """Days of delay between a predecessor finishing and its successor starting (finish-to-start)."""

    relation = models.ForeignKey("db.IssueRelation", on_delete=models.CASCADE, related_name="planning_lags")
    lag_days = models.IntegerField(default=0)

    class Meta:
        db_table = "planning_dependency_lags"
        constraints = [
            models.UniqueConstraint(
                fields=["relation"], condition=Q(deleted_at__isnull=True), name="planning_lag_one_per_relation"
            )
        ]


class MilestoneFlag(ProjectBaseModel):
    """Marks a work item as a milestone, drawn as a diamond on the timeline."""

    issue = models.ForeignKey("db.Issue", on_delete=models.CASCADE, related_name="planning_milestones")

    class Meta:
        db_table = "planning_milestones"
        constraints = [
            models.UniqueConstraint(
                fields=["issue"], condition=Q(deleted_at__isnull=True), name="planning_milestone_one_per_issue"
            )
        ]


class Baseline(ProjectBaseModel):
    """A named snapshot of the planned dates of a project, or of one cycle in it."""

    name = models.CharField(max_length=255)
    cycle = models.ForeignKey("db.Cycle", null=True, blank=True, on_delete=models.SET_NULL, related_name="baselines")

    class Meta:
        db_table = "planning_baselines"
        ordering = ("-created_at",)


class BaselineItem(ProjectBaseModel):
    baseline = models.ForeignKey(Baseline, on_delete=models.CASCADE, related_name="items")
    issue = models.ForeignKey("db.Issue", on_delete=models.CASCADE, related_name="planning_baseline_items")
    start_date = models.DateField(null=True, blank=True)
    target_date = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "planning_baseline_items"
        constraints = [
            models.UniqueConstraint(
                fields=["baseline", "issue"], condition=Q(deleted_at__isnull=True), name="planning_baseline_item_uniq"
            )
        ]
