# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""A public (EXTERNAL) reply by the team is recorded as a response and emailed to the client."""

from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from plane.db.models import IssueActivity, IssueComment


@receiver(post_save, sender=IssueComment, dispatch_uid="support_public_reply")
def on_comment_saved(sender, instance, created, **kwargs):
    if not created or instance.access != "EXTERNAL":
        return
    # Client replies are already handled by the portal and inbound email.
    if instance.external_source == "support_customer":
        return

    from plane.support.models import SupportTicket
    from plane.support.services.tickets import mark_agent_reply
    from plane.support.tasks import send_public_reply_email

    ticket = SupportTicket.objects.filter(issue_id=instance.issue_id).first()
    if ticket is None:
        return
    # The note left when tickets are merged is not an answer: it must not stop the first-response clock.
    if instance.external_source != "support_merge":
        mark_agent_reply(ticket, instance)
    comment_id = str(instance.id)
    transaction.on_commit(lambda: send_public_reply_email.delay(comment_id))


@receiver(post_save, sender=IssueActivity, dispatch_uid="support_sla_on_activity")
def on_activity_saved(sender, instance, created, **kwargs):
    """State and priority changes move SLA clocks."""
    if not created or instance.field not in ("state", "priority") or instance.issue_id is None:
        return
    from plane.support.models import SupportTicket
    from plane.support.tasks import refresh_ticket_sla

    ticket_id = SupportTicket.objects.filter(issue_id=instance.issue_id).values_list("id", flat=True).first()
    if ticket_id:
        tid = str(ticket_id)
        transaction.on_commit(lambda: refresh_ticket_sla.delay(tid))


from celery.signals import task_postrun  # noqa: E402

ISSUE_ACTIVITY_TASK = "plane.bgtasks.issue_activities_task.issue_activity"


@task_postrun.connect(dispatch_uid="support_sla_issue_activity_postrun")
def on_issue_activity_done(sender=None, task_id=None, task=None, args=None, kwargs=None, **extra):
    """Plane writes activity with bulk_create, so refresh the SLA clocks when its task finishes."""
    name = getattr(sender, "name", None) or getattr(task, "name", None)
    issue_id = (kwargs or {}).get("issue_id")
    if name != ISSUE_ACTIVITY_TASK or not issue_id:
        return
    try:
        from plane.support.models import SupportTicket
        from plane.support.tasks import refresh_ticket_sla

        ticket_id = SupportTicket.objects.filter(issue_id=issue_id).values_list("id", flat=True).first()
        if ticket_id:
            refresh_ticket_sla.delay(str(ticket_id))
    except Exception:
        import logging

        logging.getLogger("plane.support").exception("support: could not queue SLA refresh")
