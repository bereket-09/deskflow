# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Jira-style time tracking: estimates per work item and work log entries, with a billable flag."""

# Django imports
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

# Module imports
from plane.db.models.project import ProjectBaseModel

# A single entry can't exceed a day and a half of continuous work (catches "150h" typos)
MAX_ENTRY_MINUTES = 36 * 60


class WorkLog(ProjectBaseModel):
    # fork: approval workflow for timesheets
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    issue = models.ForeignKey("db.Issue", on_delete=models.CASCADE, related_name="work_logs")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="work_logs")
    started_at = models.DateTimeField(default=timezone.now)
    minutes = models.PositiveIntegerField(validators=[MinValueValidator(1), MaxValueValidator(MAX_ENTRY_MINUTES)])
    description = models.TextField(blank=True, default="")
    billable = models.BooleanField(default=True)
    external_source = models.CharField(max_length=255, null=True, blank=True)
    external_id = models.CharField(max_length=255, null=True, blank=True)
    # fork: approval state, who decided and when, and the reviewer's note on a rejection
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="approved_work_logs"
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    rejection_note = models.TextField(blank=True, default="")

    class Meta:
        db_table = "time_work_logs"
        ordering = ("-started_at",)
        indexes = [
            models.Index(fields=["workspace", "started_at"], name="worklog_ws_started_idx"),
            models.Index(fields=["user", "started_at"], name="worklog_user_started_idx"),
            models.Index(fields=["issue"], name="worklog_issue_idx"),
            models.Index(fields=["workspace", "status"], name="worklog_ws_status_idx"),
        ]

    def __str__(self):
        return f"{self.user_id} {self.minutes}m on {self.issue_id}"


class IssueEstimate(ProjectBaseModel):
    """Original estimate and remaining estimate, as in Jira. Spent time is the sum of work logs."""

    issue = models.OneToOneField("db.Issue", on_delete=models.CASCADE, related_name="time_estimate")
    original_minutes = models.PositiveIntegerField(null=True, blank=True)
    # Null means "work it out": original estimate minus time spent, never below zero
    remaining_minutes = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        db_table = "time_issue_estimates"
