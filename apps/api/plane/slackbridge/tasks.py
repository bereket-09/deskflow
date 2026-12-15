# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Celery tasks: route issue activity to Slack hooks, deliver messages, and send due date reminders."""

# Python imports
import logging
from datetime import datetime, timedelta

# Django imports
from django.db import IntegrityError, transaction
from django.utils import timezone

# Third party imports
import pytz
import requests
from celery import shared_task

# Module imports
from plane.roles.restrictions import allowed_audience, restricted_issue_ids
from plane.db.models import (
    EmailNotificationLog,
    Issue,
    IssueActivity,
    IssueAssignee,
    IssueComment,
    IssueSubscriber,
    Notification,
    User,
    UserNotificationPreference,
    Workspace,
)
from plane.slackbridge import messages
from plane.slackbridge.models import (
    EVENT_ASSIGNED,
    EVENT_COMMENTED,
    EVENT_CREATED,
    EVENT_DUE_SOON,
    EVENT_OVERDUE,
    EVENT_PRIORITY_URGENT,
    EVENT_STATE_CHANGED,
    DueReminderLog,
    DueReminderSetting,
    SlackChannelHook,
)

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = 5
MAX_OVERDUE_DAYS = 14  # stop nagging about items that are overdue for longer than this
LOG_RETENTION_DAYS = 30


# ---------------------------------------------------------------- delivery


def post_to_slack(url, payload):
    """POST once. Returns (ok, retryable, detail)."""
    try:
        response = requests.post(url, json=payload, timeout=REQUEST_TIMEOUT)
    except requests.RequestException as exc:
        return False, True, f"{type(exc).__name__}"
    if 200 <= response.status_code < 300:
        return True, False, str(response.status_code)
    retryable = response.status_code == 429 or response.status_code >= 500
    body = (response.text or "")[:200]
    return False, retryable, f"{response.status_code} {body}".strip()


def record_result(hook, ok, detail):
    SlackChannelHook.objects.filter(pk=hook.pk).update(
        last_status="ok" if ok else "error",
        last_error="" if ok else detail[:500],
        last_sent_at=timezone.now(),
    )


def deliver(hook, payload):
    """Synchronous single attempt, used by the test endpoint. Returns (ok, detail)."""
    ok, _, detail = post_to_slack(hook.webhook_url, payload)
    record_result(hook, ok, detail)
    return ok, detail


@shared_task(bind=True, max_retries=3)
def send_slack_message(self, hook_id, payload):
    hook = SlackChannelHook.objects.filter(pk=hook_id, is_active=True).first()
    if hook is None:
        return
    ok, retryable, detail = post_to_slack(hook.webhook_url, payload)
    if not ok and retryable and self.request.retries < self.max_retries:
        raise self.retry(countdown=2 ** (self.request.retries + 1) * 5)
    record_result(hook, ok, detail)


# ------------------------------------------------------- activity -> events


def hook_accepts(hook, event, issue, priority=None, label_names=None):
    if not hook.is_active or event not in hook.events:
        return False
    if hook.priorities and (priority or issue.priority) not in hook.priorities:
        return False
    if hook.labels:
        wanted = {name.strip().lower() for name in hook.labels}
        have = {name.lower() for name in (label_names if label_names is not None else messages.issue_label_names(issue))}
        if not wanted & have:
            return False
    return True


def is_customer_board(project_id):
    """A board customers (guests) are members of, or one linked to a support customer."""
    from plane.db.models import ProjectMember
    from plane.support.models import CustomerBoard

    return (
        ProjectMember.objects.filter(project_id=project_id, is_active=True, role=5).exists()
        or CustomerBoard.objects.filter(project_id=project_id).exists()
    )


def events_for_activity(activity, issue):
    """Map one IssueActivity row to (event, kwargs for the message) pairs."""
    field, verb = activity.field, activity.verb
    if verb == "created" and not field:
        events = [(EVENT_CREATED, {})]
        if issue.priority == "urgent":
            events.append((EVENT_PRIORITY_URGENT, {}))
        return events
    if field == "state":
        return [(EVENT_STATE_CHANGED, {"old_value": activity.old_value, "new_value": activity.new_value})]
    if field == "assignees" and activity.new_identifier:
        return [(EVENT_ASSIGNED, {"new_value": activity.new_value})]
    if field == "comment" and verb == "created":
        text = ""
        comment = IssueComment.objects.filter(pk=activity.issue_comment_id).first() if activity.issue_comment_id else None
        if comment is not None:
            # Internal notes never go to the channel of a board customers can see
            if comment.access == "INTERNAL" and is_customer_board(issue.project_id):
                return []
            text = comment.comment_stripped or ""
        return [(EVENT_COMMENTED, {"detail": text})]
    if field == "priority" and activity.new_value == "urgent":
        return [(EVENT_PRIORITY_URGENT, {})]
    return []


def route_activities(activities):
    """Queue Slack messages for the given activities. Returns the number queued."""
    queued = 0
    hooks_by_project = {}
    # A channel is read by everyone in it, so restricted work items never post there
    restricted = restricted_issue_ids({a.issue_id for a in activities})
    for activity in activities:
        if str(activity.issue_id) in restricted:
            continue
        issue = (
            Issue.issue_objects.select_related("project", "workspace", "state").filter(pk=activity.issue_id).first()
        )
        if issue is None:
            continue
        if issue.project_id not in hooks_by_project:
            hooks_by_project[issue.project_id] = list(
                SlackChannelHook.objects.filter(project_id=issue.project_id, is_active=True)
            )
        hooks = hooks_by_project[issue.project_id]
        if not hooks:
            continue
        label_names = messages.issue_label_names(issue)
        for event, extra in events_for_activity(activity, issue):
            targets = [h for h in hooks if hook_accepts(h, event, issue, label_names=label_names)]
            if not targets:
                continue
            payload = messages.build_issue_message(event, issue, actor=activity.actor, **extra)
            for hook in targets:
                send_slack_message.delay(str(hook.pk), payload)
                queued += 1
    return queued


@shared_task
def dispatch_issue_events(issue_id, epoch):
    activities = list(IssueActivity.objects.filter(issue_id=issue_id, epoch=epoch).select_related("actor"))
    return route_activities(activities)


# ------------------------------------------------------------ due reminders


def due_text(issue, today, kind):
    delta = (issue.target_date - today).days
    if kind == EVENT_OVERDUE:
        return f"Overdue by {-delta} day{'s' if delta != -1 else ''} (due {issue.target_date.isoformat()})"
    if delta == 0:
        return f"Due today ({issue.target_date.isoformat()})"
    if delta == 1:
        return f"Due tomorrow ({issue.target_date.isoformat()})"
    return f"Due in {delta} days ({issue.target_date.isoformat()})"


def _first_time(issue, today, kind, target):
    """Claim the (issue, day, kind, target) slot. False when it was already reminded."""
    try:
        with transaction.atomic():
            DueReminderLog.objects.create(issue=issue, on_date=today, kind=kind, target=target)
        return True
    except IntegrityError:
        return False


def due_recipients(issue):
    """Assignees and watchers (subscribers) of an item, active users only, and only people who may see it."""
    ids = set(IssueAssignee.objects.filter(issue=issue, assignee__is_active=True).values_list("assignee_id", flat=True))
    ids |= set(
        IssueSubscriber.objects.filter(issue=issue, subscriber__is_active=True).values_list("subscriber_id", flat=True)
    )
    return sorted(allowed_audience(issue, ids), key=str)


def email_recipients(user_ids):
    """Who may get an email: not a placeholder address, and property-change mail not switched off."""
    users = User.objects.filter(id__in=user_ids, is_active=True).exclude(email__iendswith=".invalid")
    off = set(
        UserNotificationPreference.objects.filter(user_id__in=user_ids, property_change=False).values_list(
            "user_id", flat=True
        )
    )
    return [u.id for u in users if u.id not in off]


def _notify_assignees(issue, today, kind, text, also_email):
    receivers = due_recipients(issue)
    if not receivers or not _first_time(issue, today, kind, "inapp"):
        return 0
    issue_data = {
        "id": str(issue.id),
        "name": issue.name,
        "identifier": issue.project.identifier,
        "sequence_id": issue.sequence_id,
        "state_name": issue.state.name if issue.state_id else "",
        "state_group": issue.state.group if issue.state_id else "",
    }
    activity_data = {
        "id": None,
        "verb": "updated",
        "field": "target_date",
        "actor": None,
        "new_value": issue.target_date.isoformat(),
        "old_value": "",
        "issue_comment": "",
        "old_identifier": None,
        "new_identifier": None,
        "activity_time": timezone.now().isoformat(),
    }
    Notification.objects.bulk_create(
        [
            Notification(
                workspace=issue.workspace,
                project=issue.project,
                sender="in_app:issue_activities:due_date",
                triggered_by_id=None,
                receiver_id=receiver,
                entity_identifier=issue.id,
                entity_name="issue",
                title=text,
                data={"issue": issue_data, "issue_activity": activity_data},
            )
            for receiver in receivers
        ]
    )
    mail_to = email_recipients(receivers) if also_email else []
    if mail_to and _first_time(issue, today, kind, "email"):
        EmailNotificationLog.objects.bulk_create(
            [
                EmailNotificationLog(
                    triggered_by_id=receiver,
                    receiver_id=receiver,
                    entity_identifier=issue.id,
                    entity_name="issue",
                    entity="issue",
                    old_value="",
                    new_value=issue.target_date.isoformat(),
                    data={
                        "issue": {
                            **issue_data,
                            "project_id": str(issue.project_id),
                            "workspace_slug": issue.workspace.slug,
                        },
                        "issue_activity": {**activity_data, "id": str(issue.id), "actor": str(receiver)},
                    },
                )
                for receiver in mail_to
            ]
        )
    return len(receivers)


def run_due_reminders(now=None):
    """Create in-app notifications and queue Slack posts for due soon and overdue items."""
    now = now or timezone.now()
    summary = {"notifications": 0, "slack": 0}
    for workspace in Workspace.objects.all():
        setting = DueReminderSetting.objects.filter(workspace=workspace).first() or DueReminderSetting(
            workspace=workspace
        )
        try:
            tz = pytz.timezone(workspace.timezone or "UTC")
        except pytz.UnknownTimeZoneError:
            tz = pytz.UTC
        local = now.astimezone(tz)
        if local.time() < setting.remind_at:
            continue
        today = local.date()
        issues = (
            Issue.issue_objects.filter(
                workspace=workspace,
                target_date__isnull=False,
                target_date__lte=today + timedelta(days=setting.days_before),
                target_date__gte=today - timedelta(days=MAX_OVERDUE_DAYS),
            )
            .exclude(state__group__in=["completed", "cancelled"])
            .select_related("project", "workspace", "state")
        )
        hooks_by_project = {}
        issues = list(issues)
        restricted = restricted_issue_ids([i.id for i in issues])
        for issue in issues:
            kind = EVENT_OVERDUE if issue.target_date < today else EVENT_DUE_SOON
            text = due_text(issue, today, kind)
            summary["notifications"] += _notify_assignees(issue, today, kind, text, setting.also_email)
            if issue.project_id not in hooks_by_project:
                hooks_by_project[issue.project_id] = list(
                    SlackChannelHook.objects.filter(project_id=issue.project_id, is_active=True)
                )
            label_names = None
            for hook in [] if str(issue.id) in restricted else hooks_by_project[issue.project_id]:
                if kind not in hook.events:
                    continue
                if hook.labels and label_names is None:
                    label_names = messages.issue_label_names(issue)
                if not hook_accepts(hook, kind, issue, label_names=label_names):
                    continue
                if not _first_time(issue, today, kind, f"hook:{hook.pk}"):
                    continue
                payload = messages.build_issue_message(kind, issue, due_text=text)
                send_slack_message.delay(str(hook.pk), payload)
                summary["slack"] += 1
    cutoff = (now - timedelta(days=LOG_RETENTION_DAYS)).date()
    DueReminderLog.objects.filter(on_date__lt=cutoff).delete(soft=False)
    return summary


@shared_task
def send_due_reminders():
    return run_due_reminders()
