# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""ProjectTeam groupings of projects inside one workspace (Customers, Internal, ...)."""

from django.db import models

from plane.db.models.base import BaseModel


class ProjectTeam(BaseModel):
    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="workspace_project_teams")
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True, default="")
    sort_order = models.FloatField(default=65535)

    class Meta:
        db_table = "project_teams"
        ordering = ("sort_order", "name")
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "name"], condition=models.Q(deleted_at__isnull=True), name="project_team_name_unique"
            )
        ]

    def __str__(self):
        return self.name


class ProjectTeamLink(BaseModel):
    """A project belongs to at most one team."""

    team = models.ForeignKey(ProjectTeam, on_delete=models.CASCADE, related_name="project_team_links")
    project = models.ForeignKey("db.Project", on_delete=models.CASCADE, related_name="project_team_links")
    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="+")
    sort_order = models.FloatField(default=65535)

    class Meta:
        db_table = "project_team_links"
        ordering = ("sort_order", "created_at")
        constraints = [
            models.UniqueConstraint(
                fields=["project"], condition=models.Q(deleted_at__isnull=True), name="project_team_link_unique"
            )
        ]
