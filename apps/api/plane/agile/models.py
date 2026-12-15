# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Jira-style sprint state kept next to Plane cycles (a cycle is a sprint)."""

# Django imports
from django.conf import settings
from django.db import models

# Module imports
from plane.db.models.project import ProjectBaseModel

PLANNED, ACTIVE, CLOSED = "planned", "active", "closed"
STATUS_CHOICES = ((PLANNED, "Planned"), (ACTIVE, "Active"), (CLOSED, "Closed"))


class SprintState(ProjectBaseModel):
    cycle = models.OneToOneField("db.Cycle", on_delete=models.CASCADE, related_name="sprint_state")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PLANNED)
    goal = models.TextField(blank=True, default="")
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="completed_sprints"
    )
    carried_over_to = models.ForeignKey(
        "db.Cycle", on_delete=models.SET_NULL, null=True, blank=True, related_name="carried_over_from"
    )
    carried_over_count = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "agile_sprint_states"
        indexes = [models.Index(fields=["project", "status"], name="sprint_project_status_idx")]

    def __str__(self):
        return f"{self.cycle_id} {self.status}"


SWIMLANES = ("none", "assignee", "epic", "parent")
ESTIMATIONS = ("points", "count", "time")
CARD_FIELDS = ("type", "key", "epic", "priority", "estimate", "assignee", "age")


def default_card_fields():
    return list(CARD_FIELDS)


class BoardConfig(ProjectBaseModel):
    """How a project's Active sprints board is laid out. No row means the default board."""

    # [{"id": str, "name": str, "state_ids": [str], "min": int | None, "max": int | None}]
    columns = models.JSONField(default=list)
    swimlane = models.CharField(max_length=10, default="none")
    card_fields = models.JSONField(default=default_card_fields)
    estimation = models.CharField(max_length=10, default="points")

    class Meta:
        db_table = "agile_board_configs"
        constraints = [
            models.UniqueConstraint(
                fields=["project"], condition=models.Q(deleted_at__isnull=True), name="board_config_one_per_project"
            )
        ]

    def __str__(self):
        return f"board {self.project_id}"


class ListSection(ProjectBaseModel):
    """A named box on the Work Items list / backlog, independent of status or sprint (Jira-style)."""

    name = models.CharField(max_length=120)
    sort_order = models.FloatField(default=65535)

    class Meta:
        db_table = "agile_list_sections"
        ordering = ("sort_order", "created_at")

    def __str__(self):
        return self.name


class ListSectionItem(ProjectBaseModel):
    """An item placed in a section; an item sits in at most one section."""

    section = models.ForeignKey(ListSection, on_delete=models.CASCADE, related_name="items")
    issue = models.ForeignKey("db.Issue", on_delete=models.CASCADE, related_name="list_section_items")
    sort_order = models.FloatField(default=65535)

    class Meta:
        db_table = "agile_list_section_items"
        ordering = ("sort_order", "created_at")
        constraints = [
            models.UniqueConstraint(
                fields=["issue"], condition=models.Q(deleted_at__isnull=True), name="list_section_item_unique_issue"
            )
        ]
