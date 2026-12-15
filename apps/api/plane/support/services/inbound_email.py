# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
Inbound email → ticket.

`process_raw_email(desk, raw_bytes)` is the single entry point, used by the IMAP
poller and the HTTP webhook. It:
  1. de-duplicates by Message-ID,
  2. drops auto-replies, bounces and bulk mail,
  3. threads replies onto an existing ticket (In-Reply-To / References, then [KEY-123] in the subject),
  4. otherwise opens a new ticket,
  5. matches the sender to a contact, or to a customer by email domain.
"""

# Python imports
import email
import email.policy
import hashlib
import logging
import re
from email.utils import getaddresses, parseaddr

# Django imports
from django.db import IntegrityError, transaction

# Module imports
from plane.support.models import (
    Customer,
    CustomerContact,
    InboundEmail,
    InboundEmailStatus,
    OutboundEmail,
    SupportDesk,
    SupportTicket,
    TicketChannel,
)
from plane.support.services.attachments import save_email_attachments
from plane.support.services.tickets import add_customer_reply, create_ticket, sanitize_html, text_to_html

logger = logging.getLogger("plane.support")

AUTO_SENDER_RE = re.compile(r"^(mailer-daemon|postmaster|no-?reply|do-?not-?reply|bounce[s]?)[@+]", re.I)
TICKET_KEY_RE = re.compile(r"\[([A-Z0-9]{1,12})-(\d+)\]")
# Lines that start the quoted history of a reply.
QUOTE_MARKERS = [
    re.compile(r"^On .{5,200} wrote:\s*$", re.M),
    re.compile(r"^-{2,}\s*Original Message\s*-{2,}", re.M | re.I),
    re.compile(r"^From:\s.+$", re.M),
    re.compile(r"^_{10,}\s*$", re.M),
    re.compile(r"^-- \s*$", re.M),  # signature separator
]


def _header(msg, name):
    value = msg.get(name)
    return str(value).strip() if value is not None else ""


def is_auto_generated(msg) -> bool:
    auto_submitted = _header(msg, "Auto-Submitted").lower()
    if auto_submitted and auto_submitted != "no":
        return True
    if _header(msg, "X-Autoreply") or _header(msg, "X-Autorespond") or _header(msg, "X-Auto-Response-Suppress"):
        return True
    if _header(msg, "Precedence").lower() in ("bulk", "junk", "list", "auto_reply"):
        return True
    if _header(msg, "List-Id") or _header(msg, "List-Unsubscribe"):
        return True
    content_type = msg.get_content_type()
    if content_type == "multipart/report":  # delivery status notifications
        return True
    _, from_addr = parseaddr(_header(msg, "From"))
    return bool(AUTO_SENDER_RE.match(from_addr or ""))


def strip_quoted_reply(text: str) -> str:
    """Keep only the new part of a reply."""
    cut = len(text)
    for marker in QUOTE_MARKERS:
        match = marker.search(text)
        if match and match.start() > 0:
            cut = min(cut, match.start())
    body = text[:cut]
    # Drop trailing "> quoted" lines.
    lines = body.rstrip().split("\n")
    while lines and lines[-1].lstrip().startswith(">"):
        lines.pop()
    return "\n".join(lines).strip()


def extract_body(msg):
    """Return (html, text) of the message, preferring the plain-text part for replies."""
    html_part = msg.get_body(preferencelist=("html",))
    text_part = msg.get_body(preferencelist=("plain",))
    html = html_part.get_content() if html_part else ""
    text = text_part.get_content() if text_part else ""
    return html, text


def _message_ids(value: str):
    return re.findall(r"<[^<>\s]+>", value or "")


def find_existing_ticket(desk: SupportDesk, msg):
    referenced = _message_ids(_header(msg, "In-Reply-To")) + _message_ids(_header(msg, "References"))
    if referenced:
        outbound = (
            OutboundEmail.objects.filter(ticket__desk=desk, message_id__in=referenced)
            .select_related("ticket")
            .first()
        )
        if outbound:
            return outbound.ticket
        ticket = SupportTicket.objects.filter(desk=desk, email_thread_id__in=referenced).first()
        if ticket:
            return ticket
        inbound = (
            InboundEmail.objects.filter(desk=desk, message_id__in=referenced, ticket__isnull=False)
            .select_related("ticket")
            .first()
        )
        if inbound:
            return inbound.ticket

    match = TICKET_KEY_RE.search(_header(msg, "Subject"))
    if match:
        identifier, sequence = match.group(1), int(match.group(2))
        return SupportTicket.objects.filter(
            desk=desk, issue__project__identifier=identifier, issue__sequence_id=sequence
        ).first()
    return None


def resolve_contact(desk: SupportDesk, from_name: str, from_addr: str):
    """Existing contact, or a new one matched to a customer by domain, or None if unknown senders are refused."""
    from_addr = (from_addr or "").strip().lower()
    if not from_addr:
        return None
    contact = CustomerContact.objects.filter(workspace_id=desk.workspace_id, email=from_addr).first()
    if contact:
        return contact if contact.is_active else None

    domain = from_addr.rsplit("@", 1)[-1]
    customer = Customer.objects.filter(
        workspace_id=desk.workspace_id, email_domains__contains=[domain], is_active=True
    ).first()
    if customer is None and not desk.accept_unknown_senders:
        return None
    try:
        with transaction.atomic():
            return CustomerContact.objects.create(
                workspace_id=desk.workspace_id,
                customer=customer,
                email=from_addr,
                name=from_name or "",
            )
    except IntegrityError:
        return CustomerContact.objects.filter(workspace_id=desk.workspace_id, email=from_addr).first()


def _log(desk, message_id, from_addr, subject, status, ticket=None, error=""):
    try:
        with transaction.atomic():
            return InboundEmail.objects.create(
                desk=desk,
                message_id=message_id,
                from_address=from_addr or "",
                subject=(subject or "")[:998],
                status=status,
                ticket=ticket,
                error=error,
            )
    except IntegrityError:
        return None


def process_raw_email(desk: SupportDesk, raw: bytes) -> InboundEmail | None:
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    message_id = _header(msg, "Message-ID") or f"<no-id-{hashlib.sha256(raw).hexdigest()}@local>"
    subject = _header(msg, "Subject")
    from_name, from_addr = parseaddr(_header(msg, "From"))
    from_addr = (from_addr or "").lower()

    if InboundEmail.objects.filter(desk=desk, message_id=message_id).exists():
        return None  # already processed

    # Never react to our own outgoing mail (prevents loops).
    if desk.email_address and from_addr == desk.email_address.lower():
        return _log(desk, message_id, from_addr, subject, InboundEmailStatus.IGNORED_AUTOREPLY)

    if is_auto_generated(msg):
        return _log(desk, message_id, from_addr, subject, InboundEmailStatus.IGNORED_AUTOREPLY)

    contact = resolve_contact(desk, from_name, from_addr)
    if contact is None:
        return _log(desk, message_id, from_addr, subject, InboundEmailStatus.IGNORED_UNKNOWN_SENDER)

    try:
        html, text = extract_body(msg)
        ticket = find_existing_ticket(desk, msg)

        if ticket is not None:
            reply_text = strip_quoted_reply(text) if text else ""
            body_html = text_to_html(reply_text) if reply_text else sanitize_html(html)
            comment = add_customer_reply(ticket=ticket, contact=contact, body_html=body_html, actor=contact.user)
            save_email_attachments(msg, ticket=ticket, comment=comment)
            return _log(desk, message_id, from_addr, subject, InboundEmailStatus.ADDED_REPLY, ticket=ticket)

        body_html = sanitize_html(html) if html else text_to_html(text)
        ticket = create_ticket(
            desk=desk,
            name=TICKET_KEY_RE.sub("", subject).strip() or "(no subject)",
            description_html=body_html,
            contact=contact,
            channel=TicketChannel.EMAIL,
            actor=contact.user,
            email_thread_id=message_id,
        )
        save_email_attachments(msg, ticket=ticket, comment=None)
        _add_cc_contacts(desk, msg)
        return _log(desk, message_id, from_addr, subject, InboundEmailStatus.CREATED_TICKET, ticket=ticket)
    except Exception as exc:  # keep the poller alive; the failure is logged and visible to admins
        logger.exception("Inbound email failed for desk %s", desk.id)
        return _log(desk, message_id, from_addr, subject, InboundEmailStatus.FAILED, error=str(exc)[:2000])


def _add_cc_contacts(desk, msg):
    """Cc'd people from a known customer's domain become contacts, so they can be invited later."""
    for name, addr in getaddresses(msg.get_all("Cc", [])):
        addr = (addr or "").lower()
        if not addr or (desk.email_address and addr == desk.email_address.lower()):
            continue
        domain = addr.rsplit("@", 1)[-1]
        customer = Customer.objects.filter(
            workspace_id=desk.workspace_id, email_domains__contains=[domain], is_active=True
        ).first()
        if customer:
            CustomerContact.objects.get_or_create(
                workspace_id=desk.workspace_id, email=addr, defaults={"customer": customer, "name": name or ""}
            )
