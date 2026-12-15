# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Custom roles: a named set of permissions, and the project members who hold one."""

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models

from plane.db.models.project import ProjectBaseModel
from plane.db.models.workspace import WorkspaceBaseModel


class Role(WorkspaceBaseModel):
    """A workspace-level role. base_role is the Plane role (Member 15 or Guest 5) the holder keeps for everything else."""

    name = models.CharField(max_length=80)
    description = models.CharField(max_length=300, blank=True, default="")
    base_role = models.PositiveSmallIntegerField(default=15)
    permissions = models.JSONField(default=list)
    # {"priority": "readonly" | "hidden", ...}: fields this role may only read, or may not see (see catalog.FIELDS)
    field_rules = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "custom_roles"
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "name"],
                condition=models.Q(deleted_at__isnull=True),
                name="custom_role_unique_name_per_workspace",
            )
        ]

    def __str__(self):
        return self.name


class RoleAssignment(ProjectBaseModel):
    """A project member holding a custom role in one project."""

    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name="assignments")
    member = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="custom_role_assignments")

    class Meta:
        db_table = "custom_role_assignments"
        constraints = [
            models.UniqueConstraint(
                fields=["project", "member"],
                condition=models.Q(deleted_at__isnull=True),
                name="custom_role_one_per_member_per_project",
            )
        ]


class ItemRestriction(ProjectBaseModel):
    """A work item marked Restricted: only the people and custom roles listed here (plus the item's creator,
    project admins and workspace admins) can see it. No row = the item is visible to everyone on the board."""

    issue = models.ForeignKey("db.Issue", on_delete=models.CASCADE, related_name="+")
    allowed_users = ArrayField(models.UUIDField(), default=list, blank=True)
    allowed_roles = ArrayField(models.UUIDField(), default=list, blank=True)
    # Jira "issue security" style: the item's assignees and its reporter (creator) keep seeing it
    allow_involved = models.BooleanField(default=True)

    class Meta:
        db_table = "custom_item_restrictions"
        constraints = [
            models.UniqueConstraint(
                fields=["issue"],
                condition=models.Q(deleted_at__isnull=True),
                name="item_restriction_one_per_issue",
            )
        ]


class BuiltinRoleRules(WorkspaceBaseModel):
    """Field rules for a built-in Plane role (Member 15 or Guest 5) across the whole workspace, in the same shape as
    Role.field_rules. People holding a custom role use that role's rules instead. Admins are never restricted."""

    base_role = models.PositiveSmallIntegerField(default=15)
    field_rules = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "custom_builtin_role_rules"
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "base_role"],
                condition=models.Q(deleted_at__isnull=True),
                name="builtin_role_rules_one_per_role",
            )
        ]
