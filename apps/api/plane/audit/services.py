# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import csv
import io
import json
import logging

from django.utils import timezone

from plane.utils.ip_address import get_client_ip

from .models import AuditLog, AuditSettings

logger = logging.getLogger("plane.audit")

MAX_UA = 512


def _actor_fields(user):
    if user is not None and getattr(user, "is_authenticated", False):
        return user, user.email or ""
    return None, ""


def record(request, action, *, user=None, workspace=None, target_type="", target_id="", target_label="", metadata=None,
           status_code=None, actor_email=""):
    """Write one audit row. Never raises: auditing must not break the request."""
    try:
        actor, email = _actor_fields(user if user is not None else getattr(request, "user", None))
        return AuditLog.objects.create(
            workspace=workspace,
            actor=actor,
            actor_email=email or actor_email,
            action=action,
            target_type=target_type,
            target_id=str(target_id or ""),
            target_label=str(target_label or "")[:255],
            metadata=metadata or {},
            ip_address=(get_client_ip(request) or "")[:64] if request is not None else "",
            user_agent=(request.META.get("HTTP_USER_AGENT", "")[:MAX_UA] if request is not None else ""),
            status_code=status_code,
        )
    except Exception:  # noqa: BLE001
        logger.exception("audit write failed for %s", action)
        return None


def get_retention_days(workspace):
    s = AuditSettings.objects.filter(workspace=workspace).first()
    return s.retention_days if s else 365


def purge_expired():
    """Delete rows older than each workspace's retention. Rows with no workspace use 365 days."""
    from plane.db.models import Workspace

    now = timezone.now()
    deleted = 0
    for ws in Workspace.objects.all():
        days = get_retention_days(ws)
        if days:
            deleted += AuditLog.objects.filter(workspace=ws, created_at__lt=now - timezone.timedelta(days=days))                .delete()[0]
    deleted += AuditLog.objects.filter(workspace__isnull=True, created_at__lt=now - timezone.timedelta(days=365))        .delete()[0]
    return deleted


CSV_COLUMNS = ["created_at", "actor_email", "action", "target_type", "target_id", "target_label", "ip_address",
               "user_agent", "status_code", "metadata"]


def _safe_cell(value):
    s = "" if value is None else str(value)
    # neutralise spreadsheet formula injection
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def to_csv(queryset):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(CSV_COLUMNS)
    for row in queryset.iterator():
        w.writerow([
            row.created_at.isoformat(),
            _safe_cell(row.actor_email), row.action, row.target_type, row.target_id,
            _safe_cell(row.target_label), row.ip_address, _safe_cell(row.user_agent), row.status_code or "",
            _safe_cell(json.dumps(row.metadata, sort_keys=True)),
        ])
    return out.getvalue()
