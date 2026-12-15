# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Slack Block Kit messages for work item events."""

# Django imports
from django.conf import settings

# Module imports
from plane.db.models import IssueAssignee, IssueLabel
from plane.slackbridge.models import (
    EVENT_ASSIGNED,
    EVENT_COMMENTED,
    EVENT_CREATED,
    EVENT_DUE_SOON,
    EVENT_OVERDUE,
    EVENT_PRIORITY_URGENT,
    EVENT_STATE_CHANGED,
)

PRIORITY_LABEL = {
    "urgent": ":red_circle: Urgent",
    "high": ":large_orange_circle: High",
    "medium": ":large_yellow_circle: Medium",
    "low": ":large_blue_circle: Low",
    "none": "None",
}

EVENT_TITLE = {
    EVENT_CREATED: ":new: New work item",
    EVENT_ASSIGNED: ":bust_in_silhouette: Assigned",
    EVENT_STATE_CHANGED: ":arrows_counterclockwise: Status changed",
    EVENT_COMMENTED: ":speech_balloon: New comment",
    EVENT_PRIORITY_URGENT: ":rotating_light: Urgent priority",
    EVENT_DUE_SOON: ":alarm_clock: Due soon",
    EVENT_OVERDUE: ":warning: Overdue",
}


def escape(text):
    """Slack mrkdwn control characters."""
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def issue_key(issue):
    return f"{issue.project.identifier}-{issue.sequence_id}"


def issue_url(issue):
    base = (settings.WEB_URL or "http://localhost:3000").rstrip("/")
    return f"{base}/{issue.workspace.slug}/browse/{issue_key(issue)}/"


def actor_name(user):
    if user is None:
        return "Someone"
    return user.display_name or user.email or "Someone"


def issue_assignee_names(issue):
    rows = IssueAssignee.objects.filter(issue=issue).select_related("assignee")
    return sorted(actor_name(row.assignee) for row in rows)


def issue_label_names(issue):
    return list(IssueLabel.objects.filter(issue=issue).values_list("label__name", flat=True))


def _truncate(text, limit):
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def build_issue_message(event, issue, actor=None, detail=None, old_value=None, new_value=None, due_text=None):
    """Return a chat.postMessage / incoming webhook payload (text fallback plus blocks)."""
    key = issue_key(issue)
    url = issue_url(issue)
    title = EVENT_TITLE.get(event, event)
    assignees = issue_assignee_names(issue)
    state_name = issue.state.name if issue.state_id else "No status"

    headline = f"*<{url}|{key}>* {escape(_truncate(issue.name, 200))}"
    if event == EVENT_STATE_CHANGED:
        context = f"{escape(actor_name(actor))} moved it: *{escape(old_value or 'None')}* → *{escape(new_value or 'None')}*"
    elif event == EVENT_ASSIGNED:
        context = f"{escape(actor_name(actor))} assigned it to *{escape(new_value or 'someone')}*"
    elif event == EVENT_COMMENTED:
        context = f"{escape(actor_name(actor))} commented"
    elif event == EVENT_CREATED:
        context = f"Created by {escape(actor_name(actor))}"
    elif event == EVENT_PRIORITY_URGENT:
        context = f"{escape(actor_name(actor))} set the priority to *Urgent*" if actor else "Priority is *Urgent*"
    elif event in (EVENT_DUE_SOON, EVENT_OVERDUE):
        context = due_text or ""
    else:
        context = detail or ""

    blocks = [
        {"type": "header", "text": {"type": "plain_text", "text": title, "emoji": True}},
        {"type": "section", "text": {"type": "mrkdwn", "text": headline}},
    ]
    if context:
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": context}]})
    if event == EVENT_COMMENTED and detail:
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": f"> {escape(_truncate(detail, 500))}"}})

    fields = [
        {"type": "mrkdwn", "text": f"*Status*\n{escape(state_name)}"},
        {"type": "mrkdwn", "text": f"*Priority*\n{PRIORITY_LABEL.get(issue.priority, issue.priority)}"},
        {"type": "mrkdwn", "text": f"*Assignee*\n{escape(', '.join(assignees)) if assignees else 'Unassigned'}"},
        {"type": "mrkdwn", "text": f"*Due*\n{issue.target_date.isoformat() if issue.target_date else 'No due date'}"},
    ]
    blocks.append({"type": "section", "fields": fields})
    blocks.append(
        {
            "type": "actions",
            "elements": [
                {"type": "button", "text": {"type": "plain_text", "text": "Open " + key}, "url": url},
            ],
        }
    )
    plain_context = context.replace("*", "")
    return {
        "text": f"{key} {_truncate(issue.name, 120)}: {plain_context}".strip(": ").strip(),
        "blocks": blocks,
    }


def build_test_message(hook):
    return {
        "text": f"Slack hook '{hook.name}' is connected to {hook.project.name}",
        "blocks": [
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f":white_check_mark: *{escape(hook.name)}* is connected to project "
                    f"*{escape(hook.project.name)}*. Selected events will be posted here.",
                },
            }
        ],
    }
