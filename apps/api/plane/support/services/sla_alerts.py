# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""SLA warnings and breaches: in-app notification, email (Django mail backend) and Slack (plane.slackbridge)."""

# Python imports
import logging

# Django imports
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

# Module imports
from plane.db.models import IssueAssignee, Notification, ProjectMember, User, UserNotificationPreference
from plane.support.models import SupportTicket

logger = logging.getLogger("plane.support")

LABEL = {"first_response": "first response", "resolution": "resolution"}


def recipients_for(ticket):
    """Assignees, or the project admins when nobody has the ticket."""
    issue = ticket.issue
    ids = set(IssueAssignee.objects.filter(issue_id=issue.id).values_list("assignee_id", flat=True))
    if not ids:
        ids = set(
            ProjectMember.objects.filter(project_id=issue.project_id, is_active=True, role=20).values_list(
                "member_id", flat=True
            )
        )
    return list(User.objects.filter(id__in=ids, is_active=True))


def alert_text(ticket, kind, level):
    key = f"{ticket.issue.project.identifier}-{ticket.issue.sequence_id}"
    what = LABEL[kind]
    if level == "breach":
        return f"{key} breached its {what} SLA: {ticket.issue.name}"
    return f"{key} is about to breach its {what} SLA: {ticket.issue.name}"


def _in_app(ticket, users, text):
    issue = ticket.issue
    Notification.objects.bulk_create(
        [
            Notification(
                workspace_id=issue.workspace_id,
                project_id=issue.project_id,
                sender="in_app:issue_activities:sla",
                triggered_by=None,
                receiver=user,
                entity_identifier=issue.id,
                entity_name="issue",
                title=text,
                data={
                    "issue": {
                        "id": str(issue.id),
                        "name": issue.name,
                        "identifier": issue.project.identifier,
                        "sequence_id": issue.sequence_id,
                        "state_name": issue.state.name if issue.state_id else "",
                        "state_group": issue.state.group if issue.state_id else "",
                    },
                    "issue_activity": {
                        "id": "",
                        "verb": "updated",
                        "field": "sla",
                        "actor": "",
                        "new_value": text,
                        "old_value": "",
                        "issue_comment": "",
                        "old_identifier": None,
                        "new_identifier": None,
                    },
                },
            )
            for user in users
        ]
    )


def _email(users, text, link):
    off = set(
        UserNotificationPreference.objects.filter(user__in=users, property_change=False).values_list("user_id", flat=True)
    )
    addresses = [u.email for u in users if u.email and not u.email.endswith(".invalid") and u.id not in off]
    if not addresses:
        return
    send_mail(
        subject=f"[SLA] {text}"[:200],
        message=f"{text}\n\n{link}\n",
        from_email=getattr(settings, "EMAIL_FROM", None) or "support@localhost",
        recipient_list=addresses,
        fail_silently=True,
    )


def _slack(ticket, text, link):
    from plane.slackbridge.models import SlackChannelHook
    from plane.slackbridge.tasks import send_slack_message

    priority = ticket.issue.priority
    for hook in SlackChannelHook.objects.filter(project_id=ticket.issue.project_id, is_active=True):
        if hook.priorities and priority not in hook.priorities:
            continue
        send_slack_message.delay(str(hook.id), {"text": f":rotating_light: {text}\n{link}"})


def send_sla_alert(ticket: SupportTicket, kind: str, level: str):
    """Deliver one warning or breach alert over every channel. Each channel failing is logged, not raised."""
    from plane.slackbridge.messages import issue_url

    text = alert_text(ticket, kind, level)
    link = issue_url(ticket.issue)
    users = recipients_for(ticket)
    for step in (
        lambda: _in_app(ticket, users, text),
        lambda: _email(users, text, link),
        lambda: _slack(ticket, text, link),
    ):
        try:
            step()
        except Exception:
            logger.exception("SLA alert step failed for ticket %s", ticket.pk)
    stamp = timezone.now()
    row = ticket.sla
    if level == "breach":
        setattr(row, f"{kind}_alerted_at", stamp)
        # A breach also covers the earlier warning.
        if getattr(row, f"{kind}_warned_at") is None:
            setattr(row, f"{kind}_warned_at", stamp)
    else:
        setattr(row, f"{kind}_warned_at", stamp)
    row.save(update_fields=[f"{kind}_alerted_at", f"{kind}_warned_at", "updated_at"])


def notify_assigned(ticket: SupportTicket, user, reason="auto-assignment"):
    """In-app and email note to an agent a ticket was just assigned to (not an actor-driven change)."""
    issue = ticket.issue
    key = f"{issue.project.identifier}-{issue.sequence_id}"
    text = f"{key} was assigned to you by {reason}: {issue.name}"
    try:
        _in_app(ticket, [user], text)
        _email([user], text, f"{getattr(settings, 'WEB_URL', '')}/{issue.workspace.slug}/browse/{key}/")
    except Exception:
        logger.exception("Assignment notice failed for %s", key)
