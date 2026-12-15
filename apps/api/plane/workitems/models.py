# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
Jira fields that Plane CE lacks, as real features (not import stand-ins):
releases (fix / affects versions), components, resolution, environment, a separate reporter,
and project custom fields. Work types reuse Plane's own IssueType / ProjectIssueType tables.
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from plane.db.models import ProjectBaseModel


class Release(ProjectBaseModel):
    """A release (Jira "fix version"). Items point at it as fix and/or affects version."""

    UNRELEASED, RELEASED, ARCHIVED = "unreleased", "released", "archived"
    STATUSES = ((UNRELEASED, "Unreleased"), (RELEASED, "Released"), (ARCHIVED, "Archived"))

    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    start_date = models.DateField(null=True, blank=True)
    release_date = models.DateField(null=True, blank=True)
    released_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUSES, default=UNRELEASED)
    sort_order = models.FloatField(default=65535)
    # Markdown release notes, generated from the closed items and edited by hand before the release ships.
    release_notes = models.TextField(blank=True, default="")
    external_source = models.CharField(max_length=255, null=True, blank=True)
    external_id = models.CharField(max_length=255, null=True, blank=True)

    class Meta:
        db_table = "wi_versions"
        ordering = ("sort_order", "release_date", "name")
        constraints = [
            models.UniqueConstraint(
                fields=["project", "name"], condition=Q(deleted_at__isnull=True), name="wi_version_unique_name"
            )
        ]


class IssueRelease(ProjectBaseModel):
    FIX, AFFECTS = "fix", "affects"
    issue = models.ForeignKey("db.Issue", on_delete=models.CASCADE, related_name="wi_versions")
    version = models.ForeignKey(Release, on_delete=models.CASCADE, related_name="issue_links")
    kind = models.CharField(max_length=10, choices=((FIX, "Fix version"), (AFFECTS, "Affects version")))

    class Meta:
        db_table = "wi_issue_versions"
        indexes = [models.Index(fields=["version", "kind"])]
        constraints = [
            models.UniqueConstraint(
                fields=["issue", "version", "kind"],
                condition=Q(deleted_at__isnull=True),
                name="wi_issue_version_unique",
            )
        ]


class Component(ProjectBaseModel):
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    lead = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    default_assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    external_source = models.CharField(max_length=255, null=True, blank=True)
    external_id = models.CharField(max_length=255, null=True, blank=True)

    class Meta:
        db_table = "wi_components"
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(
                fields=["project", "name"], condition=Q(deleted_at__isnull=True), name="wi_component_unique_name"
            )
        ]


class IssueComponent(ProjectBaseModel):
    issue = models.ForeignKey("db.Issue", on_delete=models.CASCADE, related_name="wi_components")
    component = models.ForeignKey(Component, on_delete=models.CASCADE, related_name="issue_links")

    class Meta:
        db_table = "wi_issue_components"
        constraints = [
            models.UniqueConstraint(
                fields=["issue", "component"], condition=Q(deleted_at__isnull=True), name="wi_issue_component_unique"
            )
        ]


RESOLUTIONS = [
    "Done",
    "Fixed",
    "Won't Do",
    "Won't Fix",
    "Duplicate",
    "Cannot Reproduce",
    "Incomplete",
    "Declined",
    "Known Error",
    "Workaround",
]


class IssueExtra(ProjectBaseModel):
    """One row per item for the single-valued Jira fields Plane has no column for."""

    issue = models.OneToOneField("db.Issue", on_delete=models.CASCADE, related_name="wi_extra")
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    resolution = models.CharField(max_length=64, blank=True, default="")
    resolved_at = models.DateTimeField(null=True, blank=True)
    environment = models.TextField(blank=True, default="")
    first_response_at = models.DateTimeField(null=True, blank=True)
    # Epic colour (Jira "Issue color"); used for epic chips on cards, backlog and timeline
    color = models.CharField(max_length=9, blank=True, default="")

    class Meta:
        db_table = "wi_issue_extras"


class CustomField(ProjectBaseModel):
    TEXT, PARAGRAPH, NUMBER, SELECT, MULTI, DATE, USER, CHECKBOX, URL = (
        "text",
        "paragraph",
        "number",
        "select",
        "multi_select",
        "date",
        "user",
        "checkbox",
        "url",
    )
    TYPES = [(t, t) for t in (TEXT, PARAGRAPH, NUMBER, SELECT, MULTI, DATE, USER, CHECKBOX, URL)]

    name = models.CharField(max_length=255)
    field_type = models.CharField(max_length=20, choices=TYPES)
    description = models.CharField(max_length=500, blank=True, default="")
    options = models.JSONField(default=list, blank=True)  # [{"id": "...", "label": "...", "color": "#hex"}]
    sort_order = models.FloatField(default=65535)
    is_active = models.BooleanField(default=True)
    # Only these work types show the field; empty = all types
    type_ids = models.JSONField(default=list, blank=True)
    visible_to_customers = models.BooleanField(default=False)
    external_source = models.CharField(max_length=255, null=True, blank=True)
    external_id = models.CharField(max_length=255, null=True, blank=True)

    class Meta:
        db_table = "wi_custom_fields"
        ordering = ("sort_order", "name")
        constraints = [
            models.UniqueConstraint(
                fields=["project", "name"], condition=Q(deleted_at__isnull=True), name="wi_custom_field_unique_name"
            )
        ]


class CustomFieldValue(ProjectBaseModel):
    issue = models.ForeignKey("db.Issue", on_delete=models.CASCADE, related_name="wi_field_values")
    field = models.ForeignKey(CustomField, on_delete=models.CASCADE, related_name="values")
    value = models.JSONField(null=True)

    class Meta:
        db_table = "wi_custom_field_values"
        indexes = [models.Index(fields=["field"])]
        constraints = [
            models.UniqueConstraint(
                fields=["issue", "field"], condition=Q(deleted_at__isnull=True), name="wi_field_value_unique"
            )
        ]

    def clean(self):
        from .fields import validate_value

        try:
            self.value = validate_value(self.field, self.value)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
