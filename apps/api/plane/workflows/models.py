# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Jira-style workflows: which state moves are allowed in a project, and the rules around them."""

# Django imports
from django.conf import settings
from django.db import models

# Module imports
from plane.db.models.project import ProjectBaseModel


class Workflow(ProjectBaseModel):
    project = models.OneToOneField("db.Project", on_delete=models.CASCADE, related_name="workflow")
    is_enabled = models.BooleanField(default=False)
    # Shortcuts that apply on top of the explicit transitions
    allow_any_to_done = models.BooleanField(default=False)
    allow_from_any_to_cancelled = models.BooleanField(default=True)
    # Rule: entering a completed-group state sets the resolution to "Done" when it is empty
    set_resolution_on_done = models.BooleanField(default=True)

    class Meta:
        db_table = "workflows"

    def __str__(self):
        return f"Workflow of {self.project_id}"


class WorkflowTransition(ProjectBaseModel):
    workflow = models.ForeignKey(Workflow, on_delete=models.CASCADE, related_name="transitions")
    # Null means "from any state"
    from_state = models.ForeignKey(
        "db.State", null=True, blank=True, on_delete=models.CASCADE, related_name="workflow_transitions_out"
    )
    to_state = models.ForeignKey("db.State", on_delete=models.CASCADE, related_name="workflow_transitions_in")
    name = models.CharField(max_length=255, blank=True, default="")
    # {"roles": [20, 15], "only_assignee": bool}
    conditions = models.JSONField(default=dict, blank=True)
    # {"require_fields": ["assignee", "estimate", "resolution", "comment"], "require_checklist_complete": bool}
    validators = models.JSONField(default=dict, blank=True)
    # {"assign_to_me": bool, "clear_assignee": bool, "set_resolution": "Done" | null}
    post_functions = models.JSONField(default=dict, blank=True)
    # {"required": bool, "user_ids": [...], "role_ids": [custom role ids], "admins": bool, "count": 1}
    # When required, moving an item through this transition creates an ApprovalRequest instead of changing the state.
    approval = models.JSONField(default=dict, blank=True)
    sort_order = models.FloatField(default=65535)

    class Meta:
        db_table = "workflow_transitions"
        ordering = ("sort_order", "created_at")

    def __str__(self):
        return f"{self.from_state_id or '*'} -> {self.to_state_id}"


class ApprovalRequest(ProjectBaseModel):
    """A move waiting for approval. At most one pending request per item."""

    PENDING, APPROVED, REJECTED, CANCELLED = "pending", "approved", "rejected", "cancelled"
    STATUSES = [(PENDING, "Pending"), (APPROVED, "Approved"), (REJECTED, "Rejected"), (CANCELLED, "Cancelled")]

    issue = models.ForeignKey("db.Issue", on_delete=models.CASCADE, related_name="approval_requests")
    transition = models.ForeignKey(WorkflowTransition, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    from_state = models.ForeignKey("db.State", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    to_state = models.ForeignKey("db.State", on_delete=models.CASCADE, related_name="+")
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    status = models.CharField(max_length=10, choices=STATUSES, default=PENDING)
    required_count = models.PositiveSmallIntegerField(default=1)
    # Who may decide, fixed when the request was made (user ids as strings)
    approver_ids = models.JSONField(default=list)
    decided_at = models.DateTimeField(null=True, blank=True)
    reason = models.TextField(blank=True, default="")

    class Meta:
        db_table = "workflow_approval_requests"
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["issue"],
                condition=models.Q(status="pending", deleted_at__isnull=True),
                name="workflow_one_pending_approval",
            )
        ]


class ApprovalDecision(ProjectBaseModel):
    request = models.ForeignKey(ApprovalRequest, on_delete=models.CASCADE, related_name="decisions")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    approved = models.BooleanField()
    reason = models.TextField(blank=True, default="")

    class Meta:
        db_table = "workflow_approval_decisions"
        ordering = ("created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["request", "user"], condition=models.Q(deleted_at__isnull=True), name="workflow_one_decision_per_user"
            )
        ]
