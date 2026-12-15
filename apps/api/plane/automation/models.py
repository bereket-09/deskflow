# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Jira Automation style rules: trigger, JQL condition, actions, and a log of every run."""

from django.conf import settings
from django.db import models

from plane.db.models.project import ProjectBaseModel

ITEM_CREATED = "item_created"
FIELD_CHANGED = "field_changed"
STATUS_TRANSITIONED = "status_transitioned"
COMMENT_ADDED = "comment_added"
SCHEDULED = "scheduled"
TRIGGERS = (ITEM_CREATED, FIELD_CHANGED, STATUS_TRANSITIONED, COMMENT_ADDED, SCHEDULED)


class AutomationRule(ProjectBaseModel):
    """trigger_config: field_changed {field}, status_transitioned {from_state_id, to_state_id},
    scheduled {every: "hour"|"day"|"week", at_hour: int, jql: str (items to act on; defaults to the conditions)}.
    actions: [{type, ...}] see plane.automation.actions."""

    name = models.CharField(max_length=255)
    description = models.CharField(max_length=500, blank=True, default="")
    is_enabled = models.BooleanField(default=True)
    trigger = models.CharField(max_length=30, choices=[(t, t) for t in TRIGGERS])
    trigger_config = models.JSONField(default=dict, blank=True)
    jql = models.TextField(blank=True, default="")
    actions = models.JSONField(default=list)
    run_count = models.PositiveIntegerField(default=0)
    last_run_at = models.DateTimeField(null=True, blank=True)
    last_scheduled_at = models.DateTimeField(null=True, blank=True)
    # The user the rule acts as for JQL visibility and for comments/transitions it performs
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="automation_rules"
    )

    class Meta:
        db_table = "automation_rules"
        ordering = ("created_at",)
        indexes = [models.Index(fields=["project", "is_enabled", "trigger"], name="autorule_proj_trigger_idx")]

    def __str__(self):
        return self.name


class AutomationRun(ProjectBaseModel):
    SUCCESS, FAILED, SKIPPED = "success", "failed", "skipped"
    STATUSES = [(SUCCESS, "Success"), (FAILED, "Failed"), (SKIPPED, "Skipped")]

    rule = models.ForeignKey(AutomationRule, on_delete=models.CASCADE, related_name="runs")
    issue = models.ForeignKey("db.Issue", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=10, choices=STATUSES)
    message = models.TextField(blank=True, default="")
    # [{"action": "comment", "ok": true, "detail": "..."}]
    results = models.JSONField(default=list, blank=True)
    depth = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "automation_runs"
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=["project", "-created_at"], name="autorun_proj_time_idx"),
            models.Index(fields=["rule", "issue", "-created_at"], name="autorun_rule_issue_idx"),
        ]
