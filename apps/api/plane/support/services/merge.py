# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Merge a duplicate support ticket into another one.

Everything the customer and the team built up on the duplicate moves to the target: public and internal comments,
attachments, watchers and customer contacts. The duplicate is closed, linked to the target as a duplicate and
hidden from the client portal. A public note is left on both and both histories record it.
"""

import html
import time

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from plane.db.models import (
    FileAsset,
    IssueActivity,
    IssueComment,
    IssueRelation,
    IssueSubscriber,
    State,
)
from plane.support.models import MergeRecord, SupportTicket, TicketContact


class MergeError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def ticket_key(ticket):
    return f"{ticket.issue.project.identifier}-{ticket.issue.sequence_id}"


def _note(ticket, actor, body):
    return IssueComment.objects.create(
        issue=ticket.issue,
        project_id=ticket.issue.project_id,
        workspace_id=ticket.issue.workspace_id,
        actor=actor,
        access="EXTERNAL",
        external_source="support_merge",
        comment_html=f"<p>{body}</p>",
        comment_stripped=html.unescape(body.replace("<strong>", "").replace("</strong>", "")),
    )


def validate_merge(source, target, *, is_admin):
    if source.pk == target.pk:
        raise MergeError("A ticket cannot be merged into itself")
    if source.workspace_id != target.workspace_id:
        raise MergeError("Both tickets must be in the same workspace")
    if source.merged_into_id:
        raise MergeError(f"{ticket_key(source)} was already merged into another ticket")
    if target.merged_into_id:
        raise MergeError(f"{ticket_key(target)} was itself merged into another ticket: pick that one instead")
    if source.customer_id and target.customer_id and source.customer_id != target.customer_id and not is_admin:
        raise MergeError("These tickets belong to different customers. Only an admin can merge them.", 403)


def _completed_state(project_id):
    return State.objects.filter(project_id=project_id, group="completed", deleted_at__isnull=True).order_by(
        "-default", "sequence"
    ).first()


def merge_tickets(source: SupportTicket, target: SupportTicket, actor, *, is_admin=False) -> dict:
    """Merge `source` into `target`. Returns counts of what moved."""
    validate_merge(source, target, is_admin=is_admin)
    done_state = _completed_state(source.issue.project_id)
    if done_state is None:
        raise MergeError("The project of the duplicate has no completed state to close it with")

    s_issue, t_issue = source.issue, target.issue
    s_key, t_key = ticket_key(source), ticket_key(target)
    epoch = time.time()
    with transaction.atomic():
        # Comments (public and internal, threads stay intact) and attachments move to the target.
        comments = list(IssueComment.objects.filter(issue=s_issue).values_list("id", flat=True))
        IssueComment.objects.filter(issue=s_issue).update(
            issue=t_issue, project_id=t_issue.project_id, workspace_id=t_issue.workspace_id
        )
        att_qs = FileAsset.objects.filter(
            issue_id=s_issue.id, entity_type=FileAsset.EntityTypeContext.ISSUE_ATTACHMENT, deleted_at__isnull=True
        )
        attachment_ids = [str(i) for i in att_qs.values_list("id", flat=True)]
        attachments = att_qs.update(issue_id=t_issue.id, project_id=t_issue.project_id)
        record = {
            "comments": [str(c) for c in comments],
            "attachments": attachment_ids,
            "watchers": [],
            "contacts": [],
            "repointed": [],
            "target_before": {
                "customer": str(target.customer_id) if target.customer_id else None,
                "first_response_at": target.first_response_at.isoformat() if target.first_response_at else None,
            },
        }

        # Watchers: everyone following the duplicate follows the target.
        watchers = 0
        for sub in IssueSubscriber.objects.filter(issue=s_issue).values_list("subscriber_id", flat=True):
            _, created = IssueSubscriber.objects.get_or_create(
                issue=t_issue,
                subscriber_id=sub,
                defaults={"project_id": t_issue.project_id, "workspace_id": t_issue.workspace_id},
            )
            watchers += created
            if created:
                record["watchers"].append(str(sub))

        # Customer contacts: the reporter (and extra contacts) of the duplicate also see the target.
        contacts = 0
        wanted = {source.reporter_id, *source.extra_contacts.values_list("contact_id", flat=True)}
        wanted.discard(None)
        wanted.discard(target.reporter_id)
        for contact_id in wanted:
            _, created = TicketContact.objects.get_or_create(
                ticket=target, contact_id=contact_id, defaults={"workspace_id": target.workspace_id}
            )
            contacts += created
            if created:
                record["contacts"].append(str(contact_id))
        update = ["updated_at"]
        if target.customer_id is None and source.customer_id:
            target.customer_id = source.customer_id
            update.append("customer")
        if source.first_response_at and (target.first_response_at is None or source.first_response_at < target.first_response_at):
            target.first_response_at = source.first_response_at
            update.append("first_response_at")
        for field, pick in (("last_customer_activity_at", max), ("last_agent_activity_at", max)):
            values = [v for v in (getattr(source, field), getattr(target, field)) if v]
            if values and pick(values) != getattr(target, field):
                setattr(target, field, pick(values))
                update.append(field)
        target.save(update_fields=update)
        # Tickets that were merged into the duplicate before now point at the target.
        repointed = SupportTicket.objects.filter(merged_into=source)
        record["repointed"] = [str(i) for i in repointed.values_list("id", flat=True)]
        repointed.update(merged_into=target)

        # Mark as duplicate (one row per pair, whichever direction and type it had).
        previous = (
            IssueRelation.objects.filter(issue=s_issue, related_issue=t_issue).first()
            or IssueRelation.objects.filter(issue=t_issue, related_issue=s_issue).first()
        )
        record["relation"] = {"created": previous is None}
        if previous is None:
            rel = IssueRelation.objects.create(
                issue=s_issue,
                related_issue=t_issue,
                relation_type="duplicate",
                project_id=s_issue.project_id,
                workspace_id=s_issue.workspace_id,
                created_by=actor,
            )
            record["relation"]["id"] = str(rel.id)
        elif previous.relation_type != "duplicate":
            record["relation"].update(id=str(previous.id), type=previous.relation_type)
            previous.relation_type = "duplicate"
            previous.save(update_fields=["relation_type", "updated_at"])

        # Close the duplicate.
        old_state = s_issue.state
        record["old_state"] = str(old_state.id) if old_state else None
        record["done_state"] = str(done_state.id)
        s_issue.state = done_state
        s_issue.save()
        source.merged_into = target
        source.save(update_fields=["merged_into", "updated_at"])
        MergeRecord.objects.create(source=source, target=target, workspace_id=source.workspace_id, data=record)

        # Notes for the customer on both tickets.
        _note(source, actor, f"This ticket was merged into <strong>{t_key}</strong> and closed. Please continue there.")
        _note(target, actor, f"<strong>{s_key}</strong> was a duplicate and has been merged into this ticket.")

        # History on both tickets (bulk_create: no notification storm).
        base = {"actor": actor, "epoch": epoch, "verb": "updated"}
        IssueActivity.objects.bulk_create(
            [
                IssueActivity(
                    issue=s_issue, project_id=s_issue.project_id, workspace_id=s_issue.workspace_id,
                    field="duplicate", old_value="", new_value=t_key, old_identifier=t_issue.id,
                    comment=f"merged into {t_key}", **base,
                ),
                IssueActivity(
                    issue=t_issue, project_id=t_issue.project_id, workspace_id=t_issue.workspace_id,
                    field="duplicate", old_value="", new_value=s_key, old_identifier=s_issue.id,
                    comment=f"merged {s_key} into this ticket", **base,
                ),
                IssueActivity(
                    issue=s_issue, project_id=s_issue.project_id, workspace_id=s_issue.workspace_id,
                    field="state", old_value=old_state.name if old_state else None, new_value=done_state.name,
                    old_identifier=old_state.id if old_state else None, new_identifier=done_state.id,
                    comment="closed as a duplicate", **base,
                ),
            ]
        )

        from plane.support.tasks import refresh_ticket_sla

        ids = [str(source.id), str(target.id)]
        transaction.on_commit(lambda: [refresh_ticket_sla.delay(i) for i in ids])
    return {
        "comments": len(comments),
        "attachments": attachments,
        "watchers": watchers,
        "contacts": contacts,
        "source": s_key,
        "target": t_key,
    }


def unmerge_ticket(source: SupportTicket, actor, *, is_admin=False) -> dict:
    """Undo the merge of `source`: reopen it in its previous state and take back what came from it.

    Only while the target is still open, unless an admin does it. Tickets merged before merges were recorded are
    only reopened and unlinked; nothing is moved back for them.
    """
    if not source.merged_into_id:
        raise MergeError("This ticket was not merged into another one")
    target = source.merged_into
    t_state = target.issue.state
    if t_state and t_state.group in ("completed", "cancelled") and not is_admin:
        raise MergeError(f"{ticket_key(target)} has been closed since the merge. Only an admin can undo it now.", 403)
    record = MergeRecord.objects.filter(source=source, target=target).order_by("-created_at").first()
    data = record.data if record else {}
    s_issue, t_issue = source.issue, target.issue
    s_key, t_key = ticket_key(source), ticket_key(target)
    epoch = time.time()
    with transaction.atomic():
        moved = {"comments": 0, "attachments": 0, "watchers": 0, "contacts": 0}
        if data.get("comments"):
            moved["comments"] = IssueComment.objects.filter(id__in=data["comments"], issue=t_issue).update(
                issue=s_issue, project_id=s_issue.project_id, workspace_id=s_issue.workspace_id
            )
        if data.get("attachments"):
            moved["attachments"] = FileAsset.objects.filter(id__in=data["attachments"], issue_id=t_issue.id).update(
                issue_id=s_issue.id, project_id=s_issue.project_id
            )
        if data.get("watchers"):
            subs = IssueSubscriber.objects.filter(issue=t_issue, subscriber_id__in=data["watchers"])
            moved["watchers"] = subs.count()
            subs.delete()
        if data.get("contacts"):
            rows = TicketContact.objects.filter(ticket=target, contact_id__in=data["contacts"])
            moved["contacts"] = rows.count()
            rows.delete()
        if data.get("repointed"):
            SupportTicket.objects.filter(id__in=data["repointed"], merged_into=target).update(merged_into=source)
        before = data.get("target_before") or {}
        fields = ["updated_at"]
        if before.get("customer") is None and target.customer_id and target.customer_id == source.customer_id:
            target.customer_id = None
            fields.append("customer")
        if before.get("first_response_at") is None and target.first_response_at == source.first_response_at:
            target.first_response_at = None
            fields.append("first_response_at")
        if len(fields) > 1:
            target.save(update_fields=fields)

        # The duplicate relation goes away (or goes back to what it was).
        rel = data.get("relation") or {}
        rels = IssueRelation.objects.filter(
            Q(issue=s_issue, related_issue=t_issue) | Q(issue=t_issue, related_issue=s_issue)
        )
        if rel.get("created") is False and rel.get("type"):
            rels.update(relation_type=rel["type"])
        else:
            for r in rels:
                r.delete()

        # Reopen in the state it had, or the project's default open state.
        done_group = ("completed", "cancelled")
        old = State.objects.filter(id=data.get("old_state"), deleted_at__isnull=True).first() if data.get("old_state") else None
        if old is None:
            old = (
                State.objects.filter(project_id=s_issue.project_id, deleted_at__isnull=True)
                .exclude(group__in=done_group)
                .order_by("-default", "sequence")
                .first()
            )
        prev_state = s_issue.state
        if old is not None:
            s_issue.state = old
            s_issue.save()
        source.merged_into = None
        source.save(update_fields=["merged_into", "updated_at"])
        if record:
            record.delete()

        _note(source, actor, f"The merge into <strong>{t_key}</strong> was undone. This ticket is open again.")
        _note(target, actor, f"The merge of <strong>{s_key}</strong> into this ticket was undone.")
        base = {"actor": actor, "epoch": epoch, "verb": "updated"}
        rows = [
            IssueActivity(
                issue=s_issue, project_id=s_issue.project_id, workspace_id=s_issue.workspace_id,
                field="duplicate", old_value=t_key, new_value="", old_identifier=t_issue.id,
                comment=f"undid the merge into {t_key}", **base,
            ),
            IssueActivity(
                issue=t_issue, project_id=t_issue.project_id, workspace_id=t_issue.workspace_id,
                field="duplicate", old_value=s_key, new_value="", old_identifier=s_issue.id,
                comment=f"undid the merge of {s_key}", **base,
            ),
        ]
        if old is not None and prev_state and prev_state.id != old.id:
            rows.append(
                IssueActivity(
                    issue=s_issue, project_id=s_issue.project_id, workspace_id=s_issue.workspace_id,
                    field="state", old_value=prev_state.name, new_value=old.name,
                    old_identifier=prev_state.id, new_identifier=old.id, comment="reopened: merge undone", **base,
                )
            )
        IssueActivity.objects.bulk_create(rows)

        from plane.support.tasks import refresh_ticket_sla

        ids = [str(source.id), str(target.id)]
        transaction.on_commit(lambda: [refresh_ticket_sla.delay(i) for i in ids])
    return {**moved, "source": s_key, "target": t_key}
