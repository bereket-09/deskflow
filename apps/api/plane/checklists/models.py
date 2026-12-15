# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Checklists on work items: named checklists, rich checklist items, and reusable templates."""

from django.conf import settings
from django.db import models

from plane.db.models.project import ProjectBaseModel
from plane.db.models.workspace import WorkspaceBaseModel


class Checklist(ProjectBaseModel):
    """A named checklist attached to a work item."""

    issue = models.ForeignKey("db.Issue", on_delete=models.CASCADE, related_name="checklists")
    name = models.CharField(max_length=255, default="Checklist")
    sort_order = models.FloatField(default=65535)

    class Meta:
        db_table = "checklists"
        ordering = ("sort_order", "created_at")
        indexes = [
            models.Index(fields=["issue", "sort_order"], name="checklist_issue_sort_idx"),
        ]

    def __str__(self):
        return f"{self.name} ({self.issue_id})"


class ChecklistItem(ProjectBaseModel):
    """An individual item inside a checklist, with denormalised issue FK for fast progress queries."""

    OPEN = "open"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    SKIPPED = "skipped"
    BLOCKED = "blocked"
    STATUS_CHOICES = (
        (OPEN, "Open"),
        (IN_PROGRESS, "In Progress"),
        (DONE, "Done"),
        (SKIPPED, "Skipped"),
        (BLOCKED, "Blocked"),
    )
    VALID_STATUSES = {OPEN, IN_PROGRESS, DONE, SKIPPED, BLOCKED}

    checklist = models.ForeignKey(Checklist, on_delete=models.CASCADE, related_name="items")
    issue = models.ForeignKey("db.Issue", on_delete=models.CASCADE, related_name="checklist_items")
    text = models.CharField(max_length=1000)
    is_checked = models.BooleanField(default=False)
    checked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="checked_checklist_items",
    )
    checked_at = models.DateTimeField(null=True, blank=True)
    is_mandatory = models.BooleanField(default=False)
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_checklist_items",
    )
    due_date = models.DateField(null=True, blank=True)
    sort_order = models.FloatField(default=65535)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=OPEN)

    class Meta:
        db_table = "checklist_items"
        ordering = ("sort_order", "created_at")
        indexes = [
            models.Index(fields=["issue", "is_checked"], name="chkitem_issue_checked_idx"),
            models.Index(fields=["checklist", "sort_order"], name="chkitem_list_sort_idx"),
            models.Index(fields=["project", "issue"], name="chkitem_proj_issue_idx"),
        ]

    def save(self, *args, **kwargs):
        if self.checklist_id:
            if not self.issue_id:
                self.issue_id = self.checklist.issue_id
            if not self.project_id:
                self.project_id = self.checklist.project_id
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.text[:40]} ({'x' if self.is_checked else ' '})"


class ChecklistTemplate(WorkspaceBaseModel):
    """Reusable checklist template, either project-scoped or workspace-wide (project=None)."""

    name = models.CharField(max_length=255)
    # List of {"text": str, "is_mandatory": bool, "status": str}
    items = models.JSONField(default=list)

    class Meta:
        db_table = "checklist_templates"
        ordering = ("name", "created_at")
        indexes = [
            models.Index(fields=["workspace", "project"], name="chktpl_ws_proj_idx"),
        ]

    def __str__(self):
        return self.name
