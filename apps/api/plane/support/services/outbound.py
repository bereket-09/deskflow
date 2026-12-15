# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Emails to clients: public replies and portal invites."""

# Python imports
import logging
from email.utils import make_msgid

# Django imports
from django.core.mail import EmailMultiAlternatives, get_connection
from django.utils.html import escape

# Module imports
from plane.license.utils.instance_value import get_email_configuration
from plane.support.models import CustomerInvite, OutboundEmail, SupportTicket
from plane.utils.email import generate_plain_text_from_html

logger = logging.getLogger("plane.support")


def _connection_and_sender():
    host, user, password, port, use_tls, use_ssl, sender = get_email_configuration()
    connection = get_connection(
        host=host,
        port=int(port or 587),
        username=user,
        password=password,
        use_tls=use_tls == "1",
        use_ssl=use_ssl == "1",
    )
    return connection, sender


def _ticket_key(ticket: SupportTicket):
    issue = ticket.issue
    return f"{issue.project.identifier}-{issue.sequence_id}"


def _wrap(inner_html, footer=""):
    return (
        '<div style="font-family:-apple-system,Segoe UI,Roboto,sans-serif;font-size:14px;line-height:1.5;color:#1f2328">'
        f"{inner_html}"
        f'<hr style="border:none;border-top:1px solid #e5e7eb;margin:24px 0 12px">'
        f'<div style="font-size:12px;color:#6b7280">{footer}</div></div>'
    )


def send_public_reply(*, ticket: SupportTicket, comment, portal_base_url: str):
    """Email an agent's public reply to the ticket's reporter, threaded so their reply comes back."""
    contact = ticket.reporter
    if contact is None or not contact.is_active or not contact.email:
        return None
    desk = ticket.desk
    key = _ticket_key(ticket)
    connection, default_sender = _connection_and_sender()
    sender_address = desk.email_address or default_sender
    display = desk.display_name or ticket.issue.project.name
    domain = (sender_address or "localhost").rsplit("@", 1)[-1]
    message_id = make_msgid(domain=domain)

    agent = comment.actor
    agent_name = (agent.display_name or agent.first_name) if agent else display
    portal_link = f"{portal_base_url.rstrip('/')}/support/tickets/{ticket.id}" if portal_base_url else ""
    footer = f"Reply to this email to answer, or open the ticket: <a href=\"{escape(portal_link)}\">{escape(key)}</a>" if portal_link else "Reply to this email to answer."
    html = _wrap(f"<p><strong>{escape(agent_name)}</strong> replied:</p>{comment.comment_html}", footer)

    headers = {"Message-ID": message_id}
    thread_root = ticket.email_thread_id
    previous = list(OutboundEmail.objects.filter(ticket=ticket).order_by("created_at").values_list("message_id", flat=True))
    references = [r for r in [thread_root, *previous] if r]
    if references:
        headers["In-Reply-To"] = references[-1]
        headers["References"] = " ".join(references[-20:])

    msg = EmailMultiAlternatives(
        subject=f"[{key}] {ticket.issue.name}",
        body=generate_plain_text_from_html(html),
        from_email=f"{display} <{sender_address}>" if sender_address else None,
        to=[contact.email],
        # Contacts added by merging tickets are copied in.
        cc=sorted(
            set(
                ticket.extra_contacts.filter(contact__is_active=True)
                .exclude(contact__email=contact.email)
                .values_list("contact__email", flat=True)
            )
        ),
        reply_to=[desk.email_address] if desk.email_address else None,
        headers=headers,
        connection=connection,
    )
    msg.attach_alternative(html, "text/html")
    msg.send()
    return OutboundEmail.objects.create(ticket=ticket, comment=comment, message_id=message_id, to_address=contact.email)


def send_invite(*, invite: CustomerInvite, inviter, portal_base_url: str):
    contact = invite.contact
    connection, sender = _connection_and_sender()
    org = contact.customer.name if contact.customer else contact.workspace.name
    link = f"{portal_base_url.rstrip('/')}/support/invite/{invite.token}"
    inviter_name = (inviter.display_name or inviter.first_name or inviter.email) if inviter else contact.workspace.name
    html = _wrap(
        f"<p>Hi {escape(contact.name or contact.email)},</p>"
        f"<p>{escape(inviter_name)} has invited you to the {escape(contact.workspace.name)} support portal "
        f"for <strong>{escape(org)}</strong>. There you can raise tickets, follow progress and reply to the team.</p>"
        f'<p><a href="{escape(link)}" style="display:inline-block;background:#3f76ff;color:#fff;padding:10px 18px;'
        f'border-radius:6px;text-decoration:none">Open the support portal</a></p>'
        f"<p>No password needed: you will get a one-time sign-in code by email.</p>",
        "This invite expires in 14 days.",
    )
    msg = EmailMultiAlternatives(
        subject=f"You're invited to the {contact.workspace.name} support portal",
        body=generate_plain_text_from_html(html),
        from_email=sender,
        to=[contact.email],
        connection=connection,
    )
    msg.attach_alternative(html, "text/html")
    msg.send()
