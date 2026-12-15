# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Reusable templates: work item templates (per project or workspace-wide) and project templates (workspace-wide)."""

from django.db import models

from plane.db.models.workspace import WorkspaceBaseModel


class WorkItemTemplate(WorkspaceBaseModel):
    """data: {title, description_html, type_id, label_ids, priority, assignee_ids, fields: {field_id: value},
    checklists: [{name, items: [{text, is_mandatory}]}], subitems: [{title, priority, type_id}]}"""

    name = models.CharField(max_length=255)
    description = models.CharField(max_length=500, blank=True, default="")
    data = models.JSONField(default=dict)

    class Meta:
        db_table = "work_item_templates"
        ordering = ("name", "created_at")
        indexes = [models.Index(fields=["workspace", "project"], name="wit_ws_proj_idx")]

    def __str__(self):
        return self.name


class ProjectTemplate(WorkspaceBaseModel):
    """A snapshot of a project's configuration (see services.snapshot_project). project is the source, if kept."""

    name = models.CharField(max_length=255)
    description = models.CharField(max_length=500, blank=True, default="")
    data = models.JSONField(default=dict)

    class Meta:
        db_table = "project_templates"
        ordering = ("name", "created_at")

    def __str__(self):
        return self.name
