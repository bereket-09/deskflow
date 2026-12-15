# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""CSAT survey sent to the reporter when a ticket is resolved. The link points at this API (local, no sign-in)."""

from django.conf import settings
from django.core.mail import send_mail

from plane.support.models import CSATSurvey, SupportTicket


def survey_link(survey):
    base = (getattr(settings, "API_BASE_URL", "") or settings.WEB_URL or "http://localhost:8000").rstrip("/")
    return f"{base}/api/support/csat/{survey.token}/"


def send_survey_if_resolved(ticket: SupportTicket, resolved_at):
    """One survey per resolution; reopening and resolving again sends a new one."""
    if resolved_at is None or ticket.reporter is None or not ticket.reporter.is_active:
        return None
    if CSATSurvey.objects.filter(ticket=ticket, created_at__gte=resolved_at).exists():
        return None
    survey = CSATSurvey.objects.create(ticket=ticket)
    key = f"{ticket.issue.project.identifier}-{ticket.issue.sequence_id}"
    send_mail(
        subject=f"[{key}] How did we do?",
        message=f"Your ticket \"{ticket.issue.name}\" was resolved. Tell us how it went:\n\n{survey_link(survey)}\n",
        from_email=getattr(settings, "EMAIL_FROM", None) or "support@localhost",
        recipient_list=[ticket.reporter.email],
        fail_silently=True,
    )
    return survey
