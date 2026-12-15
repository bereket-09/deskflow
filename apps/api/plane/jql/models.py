# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Saved JQL filters and per-user favourites."""

# Django imports
from django.conf import settings
from django.db import models
from django.db.models import Q

# Module imports
from plane.db.models.base import BaseModel


class SavedFilter(BaseModel):
    """A saved JQL query with Jira-style sharing (private, project, workspace)."""

    PRIVATE, PROJECT, WORKSPACE = "private", "project", "workspace"
    SHARED_CHOICES = (
        (PRIVATE, "Private"),
        (PROJECT, "Project"),
        (WORKSPACE, "Workspace"),
    )

    workspace = models.ForeignKey(
        "db.Workspace", on_delete=models.CASCADE, related_name="jql_saved_filters"
    )
    project = models.ForeignKey(
        "db.Project",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="jql_saved_filters",
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="jql_saved_filters",
    )
    name = models.CharField(max_length=255)
    jql = models.TextField(blank=True, default="")
    description = models.TextField(blank=True, default="")
    shared = models.CharField(max_length=20, choices=SHARED_CHOICES, default=PRIVATE)
    columns = models.JSONField(default=list, blank=True)

    class Meta:
        db_table = "jql_saved_filters"
        ordering = ("name", "-updated_at")
        indexes = [
            models.Index(fields=["workspace", "shared"], name="jql_filter_ws_shared_idx"),
            models.Index(fields=["workspace", "owner"], name="jql_filter_ws_owner_idx"),
            models.Index(fields=["project"], name="jql_filter_project_idx"),
        ]

    def __str__(self):
        return f"{self.name} ({self.shared})"


class FilterFavourite(BaseModel):
    """Per-user star / favourite flag on a saved filter."""

    saved_filter = models.ForeignKey(
        SavedFilter, on_delete=models.CASCADE, related_name="favourites"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="jql_filter_favourites",
    )

    class Meta:
        db_table = "jql_filter_favourites"
        constraints = [
            models.UniqueConstraint(
                fields=["saved_filter", "user"],
                condition=Q(deleted_at__isnull=True),
                name="jql_filter_favourite_unique",
            )
        ]

    def __str__(self):
        return f"{self.user_id} -> {self.saved_filter_id}"
