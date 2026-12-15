# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Python imports
import imaplib
import logging

# Third party imports
from celery import shared_task

# Django imports
from django.conf import settings

# Module imports
from plane.db.models import IssueComment, User
from plane.license.utils.encryption import decrypt_data
from plane.support.models import CustomerInvite, SupportDesk, SupportTicket

logger = logging.getLogger("plane.support")

IMAP_BATCH = 50


def portal_base_url():
    """Root of the client portal, which lives in the space app (same rules as plane.utils.host.base_host)."""
    path = getattr(settings, "SPACE_BASE_PATH", None)
    if not isinstance(path, str):
        path = "/spaces/"
    path = "/" + path.strip("/") + "/" if path.strip("/") else "/"
    origin = settings.SPACE_BASE_URL or settings.WEB_URL or settings.APP_BASE_URL or ""
    return origin.rstrip("/") + path


@shared_task
def send_public_reply_email(comment_id):
    from plane.support.services.outbound import send_public_reply

    comment = IssueComment.objects.filter(id=comment_id).select_related("actor", "issue").first()
    if comment is None or comment.access != "EXTERNAL":
        return
    ticket = (
        SupportTicket.objects.filter(issue_id=comment.issue_id)
        .select_related("issue__project", "desk", "reporter")
        .first()
    )
    if ticket is None:
        return
    try:
        send_public_reply(ticket=ticket, comment=comment, portal_base_url=portal_base_url())
    except Exception:
        logger.exception("Could not email public reply %s", comment_id)


@shared_task
def send_customer_invite_email(invite_id, inviter_id):
    from plane.support.services.outbound import send_invite

    invite = CustomerInvite.objects.filter(id=invite_id).select_related("contact__customer", "contact__workspace").first()
    if invite is None or not invite.is_usable:
        return
    inviter = User.objects.filter(id=inviter_id).first()
    try:
        send_invite(invite=invite, inviter=inviter, portal_base_url=portal_base_url())
    except Exception:
        logger.exception("Could not send customer invite %s", invite_id)


@shared_task
def poll_inbound_mailboxes():
    """Fetch unseen mail for every desk with IMAP configured. Scheduled every minute."""
    desks = SupportDesk.objects.filter(is_enabled=True).exclude(imap_host="").exclude(imap_username="")
    for desk in desks:
        poll_desk_mailbox.delay(str(desk.id))


@shared_task
def poll_desk_mailbox(desk_id):
    from plane.support.services.inbound_email import process_raw_email

    desk = SupportDesk.objects.filter(id=desk_id, is_enabled=True).first()
    if desk is None:
        return
    password = decrypt_data(desk.imap_password_encrypted)
    try:
        client_cls = imaplib.IMAP4_SSL if desk.imap_use_ssl else imaplib.IMAP4
        with client_cls(desk.imap_host, desk.imap_port, timeout=30) as client:
            client.login(desk.imap_username, password)
            client.select(desk.imap_folder or "INBOX")
            status, data = client.search(None, "UNSEEN")
            if status != "OK":
                return
            for num in data[0].split()[:IMAP_BATCH]:
                status, parts = client.fetch(num, "(BODY.PEEK[])")
                if status != "OK" or not parts or not isinstance(parts[0], tuple):
                    continue
                process_raw_email(desk, parts[0][1])
                # Mark as seen only after it is stored, so a crash never loses mail.
                client.store(num, "+FLAGS", "\\Seen")
    except Exception:
        logger.exception("IMAP poll failed for desk %s", desk_id)


@shared_task
def refresh_ticket_sla(ticket_id):
    """Recompute one ticket's SLA row (after a state, priority or customer change) and send any alerts."""
    from plane.support.services.sla import refresh_sla
    from plane.support.services.sla_alerts import send_sla_alert

    ticket = SupportTicket.objects.filter(pk=ticket_id, deleted_at__isnull=True).select_related("issue").first()
    if ticket is None:
        return
    sla = refresh_sla(ticket)
    for kind, level in sla.alerts:
        send_sla_alert(ticket, kind, level)
    if sla.resolved_at is not None:
        from plane.support.services.csat import send_survey_if_resolved

        try:
            send_survey_if_resolved(ticket, sla.resolved_at)
        except Exception:
            logger.exception("CSAT survey failed for ticket %s", ticket_id)


@shared_task
def check_sla_clocks():
    """Every minute: refresh the clock of each open ticket, flag breaches and send warnings."""
    tickets = SupportTicket.objects.filter(
        deleted_at__isnull=True,
        merged_into__isnull=True,
        issue__deleted_at__isnull=True,
        issue__archived_at__isnull=True,
    ).exclude(issue__state__group__in=("completed", "cancelled"))
    for ticket_id in tickets.values_list("id", flat=True).iterator():
        try:
            refresh_ticket_sla(ticket_id)
        except Exception:
            logger.exception("SLA refresh failed for ticket %s", ticket_id)


@shared_task
def escalate_unacknowledged():
    """Every minute: move unanswered P1 tickets and SLA breaches up to L2 then L3 (in-app notice, no email)."""
    from plane.support.services.escalation import escalate_due

    return escalate_due()
