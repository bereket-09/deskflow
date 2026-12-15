# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import uuid

from django.conf import settings
from django.db import models


class AuditLog(models.Model):
    """Append-only record of a security relevant or administrative action.

    Not a soft-delete model on purpose: rows are only removed by the retention task.
    Actor email/name are copied so the trail stays readable after a user is anonymised
    (anonymisation also scrubs them, see services.anonymise_user).
    """

    id = models.UUIDField(default=uuid.uuid4, primary_key=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    workspace = models.ForeignKey("db.Workspace", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    actor_email = models.CharField(max_length=255, blank=True, default="")
    action = models.CharField(max_length=64)
    target_type = models.CharField(max_length=64, blank=True, default="")
    target_id = models.CharField(max_length=64, blank=True, default="")
    target_label = models.CharField(max_length=255, blank=True, default="")
    metadata = models.JSONField(default=dict, blank=True)
    ip_address = models.CharField(max_length=64, blank=True, default="")
    user_agent = models.CharField(max_length=512, blank=True, default="")
    status_code = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        db_table = "audit_log"
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=["workspace", "-created_at"], name="audit_ws_created_idx"),
            models.Index(fields=["workspace", "action", "-created_at"], name="audit_ws_action_idx"),
            models.Index(fields=["actor", "-created_at"], name="audit_actor_created_idx"),
        ]


class AuditSettings(models.Model):
    workspace = models.OneToOneField("db.Workspace", on_delete=models.CASCADE, related_name="+")
    # 0 keeps everything forever
    retention_days = models.PositiveIntegerField(default=365)

    class Meta:
        db_table = "audit_settings"
