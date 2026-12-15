# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Public status page fed by major incidents. Off by default; admins pick which incidents are public."""

import secrets

from django.db import models

from plane.db.models import BaseModel


class StatusPageSettings(BaseModel):
    workspace = models.OneToOneField("db.Workspace", on_delete=models.CASCADE, related_name="status_page")
    is_enabled = models.BooleanField(default=False)
    title = models.CharField(max_length=120, blank=True, default="")

    class Meta:
        db_table = "statuspage_settings"


class StatusComponent(BaseModel):
    """A part of the product shown on the status page (for example "API" or "Mobile app")."""

    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="+")
    name = models.CharField(max_length=80)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "statuspage_components"
        ordering = ("position", "created_at")


class PublicIncident(BaseModel):
    """Marks one major incident as public and says how bad it is. Incidents without a row are never shown."""

    DEGRADED, OUTAGE = "degraded", "outage"
    IMPACTS = ((DEGRADED, "Degraded"), (OUTAGE, "Outage"))

    incident = models.OneToOneField("support.MajorIncident", on_delete=models.CASCADE, related_name="public_entry")
    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="+")
    is_public = models.BooleanField(default=False)
    impact = models.CharField(max_length=10, choices=IMPACTS, default=DEGRADED)
    components = models.ManyToManyField(StatusComponent, related_name="incidents", blank=True)
    # Set when subscribers were told about this incident, so toggling the flag does not mail twice.
    announced_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "statuspage_incidents"


def _token():
    return secrets.token_urlsafe(32)


class StatusSubscriber(BaseModel):
    """Someone who gets status emails. No account; the address counts only after the confirm link was opened."""

    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="+")
    email = models.EmailField()
    confirm_token = models.CharField(max_length=64, unique=True, default=_token)
    unsubscribe_token = models.CharField(max_length=64, unique=True, default=_token)
    confirmation_sent_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    unsubscribed_at = models.DateTimeField(null=True, blank=True)
    # empty = every component; otherwise only incidents touching one of these (or touching none)
    components = models.ManyToManyField(StatusComponent, related_name="subscribers", blank=True)

    class Meta:
        db_table = "statuspage_subscribers"
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "email"], condition=models.Q(deleted_at__isnull=True), name="statuspage_subscriber_unique"
            )
        ]

    @property
    def is_active(self):
        return self.confirmed_at is not None and self.unsubscribed_at is None
