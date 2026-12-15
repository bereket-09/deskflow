# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Status emails to subscribers: confirmation, new public incident, update, resolved. Every mail has an unsubscribe link."""

import logging

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.core.mail import EmailMultiAlternatives
from django.db.models import Q
from django.utils import timezone
from django.utils.html import escape

from plane.statuspage.models import PublicIncident, StatusPageSettings, StatusSubscriber
from plane.utils.email import generate_plain_text_from_html

logger = logging.getLogger("plane.statuspage")


def _api_base():
    return (getattr(settings, "API_BASE_URL", "") or getattr(settings, "WEB_URL", "") or "http://localhost:8000").rstrip("/")


def _page_url(slug):
    # the web app's own address when it runs apart from the API (APP_BASE_URL), else the shared one
    base = getattr(settings, "APP_BASE_URL", "") or getattr(settings, "WEB_URL", "") or _api_base()
    return f"{base.rstrip('/')}/status/{slug}"


def confirm_link(sub):
    # A page with a button: mail scanners that open links must not confirm anything
    return f"{_page_url(sub.workspace.slug)}?confirm={sub.confirm_token}"


def unsubscribe_link(sub):
    """The link people click: a page with an Unsubscribe button."""
    return f"{_page_url(sub.workspace.slug)}?unsubscribe={sub.unsubscribe_token}"


def one_click_unsubscribe_url(sub):
    """RFC 8058 one-click target for mail apps (POST only)."""
    return f"{_api_base()}/api/status-page/public/{sub.workspace.slug}/unsubscribe/{sub.unsubscribe_token}/"


def _send(sub, subject, inner_html, *, unsubscribe=True, extra_text=""):
    from plane.support.services.outbound import _connection_and_sender

    connection, sender = _connection_and_sender()
    footer = ""
    headers = {}
    if unsubscribe:
        link = unsubscribe_link(sub)
        footer = f'<a href="{escape(link)}">Choose components or unsubscribe</a> from status updates.'
        headers = {
            "List-Unsubscribe": f"<{one_click_unsubscribe_url(sub)}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        }
    else:
        footer = "If you did not ask for this, ignore this email and nothing will be sent to you."
    html = (
        '<div style="font-family:-apple-system,Segoe UI,Roboto,sans-serif;font-size:14px;line-height:1.5;color:#1f2328">'
        f"{inner_html}"
        '<hr style="border:none;border-top:1px solid #e5e7eb;margin:24px 0 12px">'
        f'<div style="font-size:12px;color:#6b7280">{footer}</div></div>'
    )
    msg = EmailMultiAlternatives(
        subject=subject,
        # paragraphs on their own lines in the plain-text part
        body=generate_plain_text_from_html(html.replace("</p>", "</p>\n\n").replace("<hr", "\n<hr")).strip() + extra_text + (f"\n\nUnsubscribe: {link}" if unsubscribe else ""),
        from_email=sender,
        to=[sub.email],
        headers=headers,
        connection=connection,
    )
    msg.attach_alternative(html, "text/html")
    msg.send()


def send_confirmation(sub):
    title = _title(sub.workspace)
    link = confirm_link(sub)
    _send(
        sub,
        f"Confirm your subscription to {title} status updates",
        f"<p>Confirm that you want status updates for <strong>{escape(title)}</strong>.</p>"
        f'<p><a href="{escape(link)}">Confirm subscription</a></p>',
        unsubscribe=False,
        extra_text=f"\n\nConfirm: {link}",
    )


def _title(workspace):
    cfg = StatusPageSettings.objects.filter(workspace=workspace).first()
    return (cfg.title if cfg and cfg.title else workspace.name)


def send_incident_mail(sub, entry, kind, body=None):
    inc = entry.incident
    title = _title(sub.workspace)
    heading = {"new": "New incident", "update": "Incident update", "resolved": "Incident resolved"}[kind]
    comps = ", ".join(c.name for c in entry.components.all())
    parts = [f"<p><strong>{escape(inc.title)}</strong></p>"]
    if kind == "new":
        parts.append(f"<p>Impact: {escape(entry.impact)}.</p>")
    if comps:
        parts.append(f"<p>Affected: {escape(comps)}</p>")
    if body:
        parts.append(f"<p>{escape(body)}</p>")
    if kind == "resolved":
        parts.append("<p>This incident is resolved.</p>")
    parts.append(f'<p><a href="{escape(_page_url(sub.workspace.slug))}">View the status page</a></p>')
    _send(sub, f"[{title}] {heading}: {inc.title}", "".join(parts))


def notify_subscribers(incident_id, kind, update_id=None):
    """Mail every confirmed subscriber about a public incident. Does nothing when the page or incident is not public."""
    from plane.support.models import IncidentUpdate

    entry = (
        PublicIncident.objects.filter(incident_id=incident_id, is_public=True)
        .select_related("incident", "workspace")
        .first()
    )
    if entry is None or not StatusPageSettings.objects.filter(workspace=entry.workspace, is_enabled=True).exists():
        return 0
    if kind == "new":
        if entry.announced_at:
            return 0
        entry.announced_at = timezone.now()
        entry.save(update_fields=["announced_at", "updated_at"])
    body = None
    if update_id:
        upd = IncidentUpdate.objects.filter(id=update_id, incident_id=incident_id).first()
        body = upd.body if upd else None
    sent = 0
    subs = StatusSubscriber.objects.filter(
        workspace=entry.workspace, confirmed_at__isnull=False, unsubscribed_at__isnull=True
    ).select_related("workspace")
    touched = list(entry.components.values_list("id", flat=True))
    if touched:
        # people who chose components hear only about incidents touching one of them
        subs = subs.filter(Q(components__isnull=True) | Q(components__in=touched)).distinct()
    for sub in subs:
        try:
            send_incident_mail(sub, entry, kind, body)
            sent += 1
        except Exception:
            logger.exception("Could not send status mail to subscriber %s", sub.id)
    return sent


@shared_task
def notify_subscribers_task(incident_id, kind, update_id=None):
    return notify_subscribers(incident_id, kind, update_id)


def queue(incident_id, kind, update_id=None):
    """Send after the surrounding transaction commits, in the background."""
    args = [str(incident_id), kind, str(update_id) if update_id else None]
    transaction.on_commit(lambda: notify_subscribers_task.delay(*args))
