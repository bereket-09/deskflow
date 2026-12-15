# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Scheduled email delivery of saved reports. Mail goes through the Django mail backend only."""

import logging
from html import escape

import pytz
from celery import shared_task
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.utils import timezone

from plane.customreports import services
from plane.customreports.models import ReportSchedule
from plane.db.models import ProjectMember, User, WorkspaceMember

logger = logging.getLogger(__name__)
MAX_EMAIL_ROWS = 100


def render(result, report):
    """(plain text, html) for a run_report result."""
    if result["kind"] == "chart":
        lines = [(g["label"], g["value"]) for g in result["groups"]]
        text = "\n".join(f"{k}: {v}" for k, v in lines) or "No items."
        body = "".join(f"<tr><td style='padding:2px 12px 2px 0'>{escape(str(k))}</td><td>{v}</td></tr>" for k, v in lines)
        return text, f"<table>{body}</table><p style='color:#666'>{result['total_items']} items</p>"
    cols = result["columns"]
    rows = result["rows"][:MAX_EMAIL_ROWS]
    text = "\n".join(
        " | ".join([r["key"]] + [str(r["cells"].get(c["id"], "")) for c in cols]) for r in rows
    ) or "No items."
    head = "".join(f"<th align=left style='padding-right:12px'>{escape(c['label'])}</th>" for c in cols)
    body = "".join(
        "<tr>"
        + f"<td style='padding-right:12px'>{escape(r['key'])}</td>"
        + "".join(f"<td style='padding-right:12px'>{escape(str(r['cells'].get(c['id'], '') or ''))}</td>" for c in cols)
        + "</tr>"
        for r in rows
    )
    more = f"<p style='color:#666'>Showing {len(rows)} of {result['total_items']} items.</p>"
    return text, f"<table><tr><th align=left>Key</th>{head}</tr>{body}</table>{more}"


def recipient_emails(schedule):
    """Active members the schedule names; placeholder addresses (.invalid) are never mailed."""
    members = WorkspaceMember.objects.filter(
        workspace_id=schedule.workspace_id, member_id__in=schedule.recipients, is_active=True, role__gte=15
    ).select_related("member")
    users = [m.member for m in members if m.member.is_active]
    project_id = schedule.report.project_id
    if project_id:
        allowed = set(
            ProjectMember.objects.filter(project_id=project_id, is_active=True, role__gte=15).values_list(
                "member_id", flat=True
            )
        )
        users = [u for u in users if u.id in allowed]
    return [u.email for u in users if u.email and not u.email.lower().endswith(".invalid")]


def send_schedule(schedule, now=None):
    """Run the report as the person who scheduled it and email the result. Returns the number of mails."""
    now = now or timezone.now()
    report = schedule.report
    try:
        project = None
        if report.project_id:
            project = report.project
        result = services.run_report(report.config, schedule.workspace, schedule.created_by, project)
        text, html = render(result, report)
        emails = recipient_emails(schedule)
        subject = f"[{schedule.workspace.name}] {report.name}"
        sent = 0
        for address in emails:
            msg = EmailMultiAlternatives(subject, f"{report.name}\n\n{text}", getattr(settings, "EMAIL_FROM", None) or "reports@localhost", [address])
            msg.attach_alternative(f"<h3>{escape(report.name)}</h3>{html}", "text/html")
            msg.send()
            sent += 1
        schedule.last_error = ""
        return sent
    except Exception as exc:  # one broken report must not stop the others
        logger.exception("Scheduled report %s failed", schedule.pk)
        schedule.last_error = str(exc)[:500]
        return 0
    finally:
        schedule.last_sent_at = now
        schedule.save(update_fields=["last_sent_at", "last_error", "updated_at"])


def is_due(schedule, now):
    try:
        tz = pytz.timezone(schedule.workspace.timezone or "UTC")
    except pytz.UnknownTimeZoneError:
        tz = pytz.UTC
    local = now.astimezone(tz)
    if local.hour < schedule.send_hour:
        return False
    if schedule.frequency == ReportSchedule.WEEKLY and local.weekday() != schedule.weekday:
        return False
    return schedule.last_sent_at is None or schedule.last_sent_at.astimezone(tz).date() < local.date()


def run_due_schedules(now=None):
    now = now or timezone.now()
    count = 0
    for schedule in ReportSchedule.objects.filter(is_active=True).select_related(
        "report", "workspace", "created_by", "report__project"
    ):
        if is_due(schedule, now):
            send_schedule(schedule, now)
            count += 1
    return count


@shared_task
def send_scheduled_reports():
    return run_due_schedules()
