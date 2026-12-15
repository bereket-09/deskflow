# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Workspace initiatives (groups of epics and projects) and per-project status updates."""

# Django imports
from django.conf import settings
from django.db import models

# Module imports
from plane.db.models.base import BaseModel


class Initiative(BaseModel):
    STATUS_CHOICES = (("planned", "Planned"), ("active", "Active"), ("done", "Done"), ("cancelled", "Cancelled"))

    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="initiatives")
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    lead = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="led_initiatives"
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="planned")
    start_date = models.DateField(null=True, blank=True)
    target_date = models.DateField(null=True, blank=True)
    epics = models.ManyToManyField("db.Issue", through="InitiativeEpic", related_name="initiatives")
    projects = models.ManyToManyField("db.Project", through="InitiativeProject", related_name="initiatives")

    class Meta:
        db_table = "initiatives"
        ordering = ("-created_at",)

    def __str__(self):
        return self.name


class InitiativeEpic(BaseModel):
    initiative = models.ForeignKey(Initiative, on_delete=models.CASCADE, related_name="epic_links")
    issue = models.ForeignKey("db.Issue", on_delete=models.CASCADE, related_name="initiative_links")

    class Meta:
        db_table = "initiative_epics"
        constraints = [
            models.UniqueConstraint(
                fields=["initiative", "issue"], condition=models.Q(deleted_at__isnull=True), name="initiative_epic_unique"
            )
        ]


class InitiativeProject(BaseModel):
    initiative = models.ForeignKey(Initiative, on_delete=models.CASCADE, related_name="project_links")
    project = models.ForeignKey("db.Project", on_delete=models.CASCADE, related_name="initiative_links")

    class Meta:
        db_table = "initiative_projects"
        constraints = [
            models.UniqueConstraint(
                fields=["initiative", "project"],
                condition=models.Q(deleted_at__isnull=True),
                name="initiative_project_unique",
            )
        ]


class ProjectUpdate(BaseModel):
    HEALTH_CHOICES = (("on_track", "On track"), ("at_risk", "At risk"), ("off_track", "Off track"))

    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="project_updates")
    project = models.ForeignKey("db.Project", on_delete=models.CASCADE, related_name="status_updates")
    health = models.CharField(max_length=20, choices=HEALTH_CHOICES, default="on_track")
    text = models.TextField(blank=True, default="")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="project_status_updates"
    )

    class Meta:
        db_table = "project_status_updates"
        ordering = ("-created_at",)
