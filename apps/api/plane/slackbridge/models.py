# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Slack channel hooks (incoming webhooks per project) and the workspace due date reminder settings."""

# Python imports
import base64
import hashlib
from datetime import time
from urllib.parse import urlparse

# Django imports
from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.core.validators import MaxValueValidator
from django.db import models

# Third party imports
from cryptography.fernet import Fernet, InvalidToken

# Module imports
from plane.db.models.base import BaseModel
from plane.db.models.project import ProjectBaseModel

EVENT_CREATED = "created"
EVENT_ASSIGNED = "assigned"
EVENT_STATE_CHANGED = "state_changed"
EVENT_COMMENTED = "commented"
EVENT_PRIORITY_URGENT = "priority_urgent"
EVENT_DUE_SOON = "due_soon"
EVENT_OVERDUE = "overdue"

EVENTS = (
    EVENT_CREATED,
    EVENT_ASSIGNED,
    EVENT_STATE_CHANGED,
    EVENT_COMMENTED,
    EVENT_PRIORITY_URGENT,
    EVENT_DUE_SOON,
    EVENT_OVERDUE,
)
PRIORITIES = ("urgent", "high", "medium", "low", "none")

# Slack incoming webhooks only. Anything else would let a project admin make the server call arbitrary URLs.
ALLOWED_WEBHOOK_HOSTS = ("hooks.slack.com", "hooks.slack-gov.com")


def is_valid_webhook_url(url):
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return parsed.scheme == "https" and parsed.hostname in ALLOWED_WEBHOOK_HOSTS and len(parsed.path) > len("/services/")


def _fernet():
    digest = hashlib.sha256(f"slackbridge:{settings.SECRET_KEY}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_url(url):
    return _fernet().encrypt(url.encode()).decode()


def decrypt_url(token):
    try:
        return _fernet().decrypt(token.encode()).decode()
    except (InvalidToken, ValueError):
        return ""


def mask_url(url):
    """https://hooks.slack.com/services/T00/B00/secret -> https://hooks.slack.com/services/…cret"""
    if not url:
        return ""
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.hostname}/services/…{url[-4:]}"


class SlackChannelHook(ProjectBaseModel):
    name = models.CharField(max_length=100)
    # Fernet token of the incoming webhook URL. The API only ever returns the masked form.
    webhook_url_encrypted = models.TextField()
    events = ArrayField(models.CharField(max_length=30), default=list, blank=True)
    # Empty filter lists mean "everything"
    priorities = ArrayField(models.CharField(max_length=20), default=list, blank=True)
    labels = ArrayField(models.CharField(max_length=255), default=list, blank=True)
    is_active = models.BooleanField(default=True)
    last_status = models.CharField(max_length=20, blank=True, default="")
    last_error = models.TextField(blank=True, default="")
    last_sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "slack_channel_hooks"
        ordering = ("created_at",)
        indexes = [models.Index(fields=["project", "is_active"], name="slackhook_project_active_idx")]

    @property
    def webhook_url(self):
        return decrypt_url(self.webhook_url_encrypted)

    @webhook_url.setter
    def webhook_url(self, value):
        self.webhook_url_encrypted = encrypt_url(value)

    @property
    def masked_url(self):
        return mask_url(self.webhook_url)

    def __str__(self):
        return f"{self.name} ({self.project_id})"


class DueReminderSetting(BaseModel):
    workspace = models.OneToOneField("db.Workspace", on_delete=models.CASCADE, related_name="due_reminder_setting")
    days_before = models.PositiveSmallIntegerField(default=1, validators=[MaxValueValidator(30)])
    # Local time of the workspace timezone after which the day's reminders go out
    remind_at = models.TimeField(default=time(9, 0))
    also_email = models.BooleanField(default=False)

    class Meta:
        db_table = "slack_due_reminder_settings"


class DueReminderLog(BaseModel):
    """One row per reminder sent, so an item is reminded once per day per target."""

    issue = models.ForeignKey("db.Issue", on_delete=models.CASCADE, related_name="due_reminder_logs")
    on_date = models.DateField()
    kind = models.CharField(max_length=20)  # due_soon | overdue
    target = models.CharField(max_length=64)  # inapp | email | hook:<id>

    class Meta:
        db_table = "slack_due_reminder_logs"
        constraints = [
            models.UniqueConstraint(fields=["issue", "on_date", "kind", "target"], name="slack_due_log_unique"),
        ]
