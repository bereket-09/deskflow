# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Saved custom reports and formula tables."""

import uuid

from django.conf import settings
from django.db import models

from plane.db.models.workspace import WorkspaceBaseModel


class SavedReport(WorkspaceBaseModel):
    """config: {kind: "chart"|"table", jql, group_by, metric, chart, columns: [str], formulas: [{name, formula}],
    sort, limit}. project is null for a workspace-wide report."""

    PRIVATE, SHARED = "private", "shared"
    name = models.CharField(max_length=255)
    description = models.CharField(max_length=500, blank=True, default="")
    config = models.JSONField(default=dict)
    visibility = models.CharField(max_length=10, default=PRIVATE, choices=[(PRIVATE, "Private"), (SHARED, "Shared")])
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="custom_reports"
    )

    class Meta:
        db_table = "saved_reports"
        ordering = ("name", "created_at")
        indexes = [models.Index(fields=["workspace", "project"], name="savedrep_ws_proj_idx")]

    def __str__(self):
        return self.name


class ReportSchedule(models.Model):
    """Email a saved report to chosen workspace members every day or week. Runs as the person who scheduled it."""

    DAILY, WEEKLY = "daily", "weekly"
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    report = models.ForeignKey(SavedReport, on_delete=models.CASCADE, related_name="schedules")
    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="report_schedules")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    recipients = models.JSONField(default=list)  # user ids
    frequency = models.CharField(max_length=10, default=DAILY, choices=[(DAILY, "Daily"), (WEEKLY, "Weekly")])
    weekday = models.PositiveSmallIntegerField(default=0)  # Monday = 0, used by weekly
    send_hour = models.PositiveSmallIntegerField(default=8)  # in the workspace time zone
    is_active = models.BooleanField(default=True)
    last_sent_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        db_table = "saved_report_schedules"
        ordering = ("created_at",)
