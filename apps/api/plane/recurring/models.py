# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Recurring work items: a rule per project that creates a work item from a template on a schedule."""

# Django imports
from django.db import models

# Module imports
from plane.db.models.project import ProjectBaseModel

DAILY, WEEKLY, MONTHLY, INTERVAL = "daily", "weekly", "monthly", "interval"
FREQUENCIES = (DAILY, WEEKLY, MONTHLY, INTERVAL)


class RecurringRule(ProjectBaseModel):
    name = models.CharField(max_length=255)
    is_enabled = models.BooleanField(default=True)

    # The template of the item that gets created
    title = models.CharField(max_length=255)
    description_html = models.TextField(blank=True, default="<p></p>")
    type = models.ForeignKey("db.IssueType", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    priority = models.CharField(max_length=30, default="none")
    state = models.ForeignKey("db.State", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    estimate_point = models.ForeignKey("db.EstimatePoint", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    assignee_ids = models.JSONField(default=list, blank=True)
    label_ids = models.JSONField(default=list, blank=True)
    # Put the new item into the project's currently active sprint, when there is one
    add_to_active_sprint = models.BooleanField(default=False)

    # The schedule. weekdays: 0 = Monday ... 6 = Sunday. month_day 1-31 (short months use their last day).
    frequency = models.CharField(max_length=10, choices=[(f, f) for f in FREQUENCIES], default=WEEKLY)
    weekdays = models.JSONField(default=list, blank=True)
    month_day = models.PositiveSmallIntegerField(default=1)
    interval_days = models.PositiveSmallIntegerField(default=1)
    run_time = models.TimeField(default="09:00")
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    timezone = models.CharField(max_length=64, default="UTC")

    last_run_at = models.DateTimeField(null=True, blank=True)
    next_run_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "recurring_rules"
        ordering = ("created_at",)
        indexes = [models.Index(fields=["is_enabled", "next_run_at"], name="recurring_due_idx")]

    def __str__(self):
        return self.name


class RecurringRun(ProjectBaseModel):
    """One created item per rule and period (the local date of the occurrence). Manual runs use a unique key."""

    rule = models.ForeignKey(RecurringRule, on_delete=models.CASCADE, related_name="runs")
    period_key = models.CharField(max_length=64)
    issue = models.ForeignKey("db.Issue", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    error = models.TextField(blank=True, default="")

    class Meta:
        db_table = "recurring_runs"
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["rule", "period_key"], condition=models.Q(deleted_at__isnull=True), name="recurring_run_period_uniq"
            )
        ]
