# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Creating tickets and replies, shared by the portal, inbound email and agent APIs."""

# Python imports
import json
from html import escape

# Django imports
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.utils import timezone

# Module imports
from plane.bgtasks.issue_activities_task import issue_activity
from plane.bgtasks.notification_task import notify_support_ticket
from plane.db.models import Issue, IssueComment, IssueSubscriber, StateGroup
from plane.support.models import CustomerContact, SupportDesk, SupportTicket, TicketChannel
from plane.utils.content_validator import validate_html_content

VALID_PRIORITIES = {"urgent", "high", "medium", "low", "none"}


def sanitize_html(html, fallback="<p></p>"):
    if not html:
        return fallback
    _, _, clean = validate_html_content(html)
    return clean if clean is not None else fallback


def text_to_html(text):
    """Plain text (e.g. an email body) to simple paragraphs."""
    paragraphs = [p.strip() for p in (text or "").replace("\r\n", "\n").split("\n\n")]
    return "".join(f"<p>{escape(p).replace(chr(10), '<br>')}</p>" for p in paragraphs if p) or "<p></p>"


def _record_activity(kind, data, actor_id, issue, notification=True):
    issue_activity.delay(
        type=kind,
        requested_data=json.dumps(data, cls=DjangoJSONEncoder),
        actor_id=str(actor_id) if actor_id else None,
        issue_id=str(issue.id),
        project_id=str(issue.project_id),
        current_instance=None,
        epoch=int(timezone.now().timestamp()),
        # Plane's notification task needs a real actor.
        notification=notification and actor_id is not None,
    )


def create_ticket(
    *,
    desk: SupportDesk,
    name: str,
    description_html: str,
    contact: CustomerContact | None,
    channel: str,
    actor=None,
    priority: str | None = None,
    email_thread_id: str = "",
) -> SupportTicket:
    """Create a work item in the desk's project plus its support record."""
    priority = priority if priority in VALID_PRIORITIES else desk.default_priority
    with transaction.atomic():
        issue = Issue(
            name=(name or "(no subject)")[:255],
            description_html=sanitize_html(description_html),
            priority=priority,
            project_id=desk.project_id,
        )
        if actor is not None:
            issue.save(created_by_id=actor.id)
        else:
            issue.save()
        ticket = SupportTicket.objects.create(
            issue=issue,
            desk=desk,
            workspace_id=desk.workspace_id,
            customer=contact.customer if contact else None,
            reporter=contact,
            channel=channel,
            email_thread_id=email_thread_id or "",
            last_customer_activity_at=timezone.now() if channel in (TicketChannel.PORTAL, TicketChannel.EMAIL) else None,
        )
    _start_sla(ticket)
    if actor is None:
        _auto_assign(ticket)
    if actor is not None:
        IssueSubscriber.objects.get_or_create(
            issue=issue, subscriber=actor, project_id=issue.project_id, workspace_id=issue.workspace_id
        )
    _record_activity(
        "issue.activity.created",
        {"name": issue.name, "priority": issue.priority, "channel": channel},
        actor.id if actor else None,
        issue,
    )
    if actor is None:
        # Opened by a customer (portal or email): there is no Plane user behind the activity above,
        # so the team is told directly.
        notify_support_ticket.delay(str(issue.id), "created", (contact.name or contact.email) if contact else "")
    return ticket


def _start_sla(ticket):
    from plane.support.tasks import refresh_ticket_sla

    ticket_id = str(ticket.id)
    transaction.on_commit(lambda: refresh_ticket_sla.delay(ticket_id))


def _auto_assign(ticket):
    from plane.support.services.assignment import auto_assign

    try:
        auto_assign(ticket)
    except Exception:  # assignment must never lose a ticket
        import logging

        logging.getLogger("plane.support").exception("Auto-assign failed for ticket %s", ticket.pk)


def add_customer_reply(
    *, ticket: SupportTicket, contact: CustomerContact, body_html: str, actor=None, parent_id=None
) -> IssueComment:
    """A client reply: always EXTERNAL, and it moves a waiting ticket back into the team's court."""
    issue = ticket.issue
    comment = IssueComment(
        issue=issue,
        project_id=issue.project_id,
        workspace_id=issue.workspace_id,
        comment_html=sanitize_html(body_html),
        actor=actor,
        access="EXTERNAL",
        external_source="support_customer",
        external_id=str(contact.id),
        parent_id=parent_id,
    )
    if actor is not None:
        comment.save(created_by_id=actor.id)
    else:
        comment.save()

    ticket.last_customer_activity_at = timezone.now()
    ticket.save(update_fields=["last_customer_activity_at", "updated_at"])

    desk = ticket.desk
    if desk.waiting_state_id and issue.state_id == desk.waiting_state_id:
        _move_after_customer_reply(issue, desk)
    elif issue.state and issue.state.group in (StateGroup.COMPLETED.value, StateGroup.CANCELLED.value):
        # A reply on a closed ticket reopens it.
        _move_after_customer_reply(issue, desk)

    _record_activity(
        "comment.activity.created",
        {"id": str(comment.id), "comment_html": comment.comment_html, "access": "EXTERNAL"},
        actor.id if actor else None,
        issue,
    )
    if actor is None:
        notify_support_ticket.delay(str(issue.id), "replied", contact.name or contact.email)
    return comment


def _move_after_customer_reply(issue, desk):
    target = desk.reopen_state_id
    if not target:
        from plane.db.models import State

        default_state = State.objects.filter(project_id=issue.project_id, default=True).first()
        target = default_state.id if default_state else None
    if target and target != issue.state_id:
        issue.state_id = target
        issue.save()


def mark_agent_reply(ticket: SupportTicket, comment: IssueComment):
    """Called when a team member posts a public (EXTERNAL) reply."""
    now = timezone.now()
    fields = ["last_agent_activity_at", "updated_at"]
    ticket.last_agent_activity_at = now
    if ticket.first_response_at is None:
        ticket.first_response_at = now
        fields.append("first_response_at")
    ticket.save(update_fields=fields)
    _start_sla(ticket)
