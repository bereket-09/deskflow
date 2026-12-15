# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The things a rule can do. Each runner returns (detail, events): events describe the changes it made so that
other rules can react to them (the engine limits that chain)."""

import html
import re

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from plane.db.models import (
    Issue,
    IssueAssignee,
    IssueComment,
    IssueLabel,
    Label,
    Notification,
    ProjectMember,
    State,
)
from plane.workflows.approvals import config_of as approval_config_of
from plane.workflows.services import apply_post_functions, check_transition
from plane.workitems.activity import record_activity
from plane.workitems.fields import validate_value
from plane.workitems.models import CustomField, CustomFieldValue

PRIORITIES = {"none", "urgent", "high", "medium", "low"}
SETTABLE = {"priority", "target_date", "start_date", "name"}
MAX_TEXT = 5000
ACTION_TYPES = ("set_field", "assign", "transition", "comment", "add_label", "notify", "create_subitem", "slack")


class ActionError(Exception):
    """An action cannot run; the message is shown in the run log."""


def smart(text, issue):
    """Replace {{issue.key}}, {{issue.name}}, {{issue.state}}, {{issue.priority}}, {{issue.assignee}}."""
    values = {
        "issue.key": f"{issue.project.identifier}-{issue.sequence_id}",
        "issue.name": issue.name,
        "issue.state": issue.state.name if issue.state_id else "",
        "issue.priority": issue.priority,
        "issue.assignee": ", ".join(
            a.display_name for a in (ia.assignee for ia in IssueAssignee.objects.filter(issue=issue).select_related("assignee"))
        ),
    }
    return re.sub(r"\{\{\s*([\w.]+)\s*\}\}", lambda m: str(values.get(m.group(1), m.group(0))), str(text or ""))[:MAX_TEXT]


def validate_action(action, project):
    """Raise ValidationError when an action definition cannot work in this project."""
    if not isinstance(action, dict) or action.get("type") not in ACTION_TYPES:
        raise ValidationError({"actions": f"Unknown action. Use one of: {', '.join(ACTION_TYPES)}."})
    t = action["type"]
    if t == "set_field":
        key = action.get("field")
        if key in SETTABLE:
            if key == "priority" and action.get("value") not in PRIORITIES:
                raise ValidationError({"actions": "Unknown priority."})
        elif str(key or "").startswith("custom:"):
            field = CustomField.objects.filter(project=project, pk=str(key)[7:]).first()
            if field is None:
                raise ValidationError({"actions": "Unknown custom field."})
            try:
                validate_value(field, action.get("value"))
            except ValueError as exc:
                raise ValidationError({"actions": str(exc)})
        else:
            raise ValidationError({"actions": "That field cannot be set by a rule."})
    elif t == "assign":
        if action.get("to") not in ("user", "reporter", "unassigned"):
            raise ValidationError({"actions": "Assign to a user, the reporter, or unassigned."})
        if action["to"] == "user" and not ProjectMember.objects.filter(
            project=project, member_id=action.get("user_id"), is_active=True
        ).exists():
            raise ValidationError({"actions": "The assignee is not a member of this project."})
    elif t == "transition":
        if not State.objects.filter(project=project, pk=action.get("state_id")).exists():
            raise ValidationError({"actions": "Unknown status."})
    elif t == "comment":
        if not str(action.get("body") or "").strip():
            raise ValidationError({"actions": "A comment needs text."})
    elif t == "add_label":
        if not (action.get("label_id") or str(action.get("label_name") or "").strip()):
            raise ValidationError({"actions": "Pick a label."})
    elif t == "notify":
        if not (action.get("user_ids") or action.get("to")) or not str(action.get("message") or "").strip():
            raise ValidationError({"actions": "Pick who to notify and write a message."})
    elif t == "create_subitem":
        if not str(action.get("title") or "").strip():
            raise ValidationError({"actions": "A sub-item needs a title."})
    elif t == "slack":
        from plane.slackbridge.models import SlackChannelHook

        if not SlackChannelHook.objects.filter(project=project, pk=action.get("hook_id")).exists():
            raise ValidationError({"actions": "Pick a Slack channel hook set up in this project."})
        if not str(action.get("text") or "").strip():
            raise ValidationError({"actions": "Write the Slack message."})


def _event(trigger, issue, actor, field=None, old=None, new=None):
    return {"trigger": trigger, "issue_id": str(issue.id), "actor_id": str(actor.id) if actor else None,
            "field": field, "old": old, "new": new}


def run_set_field(action, issue, actor):
    key, value = action["field"], action.get("value")
    if key in SETTABLE:
        old = getattr(issue, key)
        if key == "name":
            value = smart(value, issue)[:255]
        elif key in ("target_date", "start_date"):
            value = value or None
        if str(old or "") == str(value or ""):
            return "already set", []
        setattr(issue, key, value)
        issue.save(update_fields=[key, "updated_at"])
        record_activity(issue, actor, key, str(old or ""), str(value or ""), comment=f"automation changed {key} to {value}")
        return f"{key} = {value}", [_event("field_changed", issue, actor, key, str(old or ""), str(value or ""))]
    field = CustomField.objects.get(project_id=issue.project_id, pk=key[7:])
    cleaned = validate_value(field, value)
    existing = CustomFieldValue.objects.filter(issue=issue, field=field).first()
    old = existing.value if existing else None
    if old == cleaned:
        return "already set", []
    CustomFieldValue.objects.update_or_create(
        issue=issue, field=field,
        defaults={"value": cleaned, "project_id": issue.project_id, "workspace_id": issue.workspace_id},
    )
    record_activity(issue, actor, field.name, str(old or ""), str(cleaned or ""), comment=f"automation set {field.name}")
    return f"{field.name} = {cleaned}", [_event("field_changed", issue, actor, field.name, str(old or ""), str(cleaned or ""))]


def run_assign(action, issue, actor):
    current = list(IssueAssignee.objects.filter(issue=issue).values_list("assignee_id", flat=True))
    to = action["to"]
    if to == "unassigned":
        target = []
    elif to == "reporter":
        if not issue.created_by_id:
            raise ActionError("The item has no reporter.")
        target = [issue.created_by_id]
    else:
        target = [action["user_id"]]
    if {str(i) for i in current} == {str(i) for i in target}:
        return "already assigned", []
    IssueAssignee.objects.filter(issue=issue).delete()
    IssueAssignee.objects.bulk_create(
        [IssueAssignee(issue=issue, assignee_id=u, project_id=issue.project_id, workspace_id=issue.workspace_id) for u in target]
    )
    record_activity(issue, actor, "assignees", "", "", comment="automation changed the assignees")
    return f"assigned to {to}", [_event("field_changed", issue, actor, "assignees")]


def run_transition(action, issue, actor):
    state = State.objects.filter(project_id=issue.project_id, pk=action["state_id"]).first()
    if state is None:
        raise ActionError("The status no longer exists.")
    if issue.state_id == state.id:
        return "already in that status", []
    try:
        transition = check_transition(issue, state.id, actor)
    except ValidationError as exc:
        raise ActionError(f"Workflow does not allow it: {exc.detail}")
    if approval_config_of(transition):
        raise ActionError(f"Moving to {state.name} needs approval, so a rule cannot do it.")
    old = issue.state
    issue.state = state
    issue.save()
    apply_post_functions(issue, old.id if old else None, state.id, actor)
    record_activity(
        issue, actor, "state", old.name if old else "", state.name, comment=f"automation moved it to {state.name}",
        old_identifier=old.id if old else None, new_identifier=state.id,
    )
    return f"moved to {state.name}", [_event("status_transitioned", issue, actor, "state", old.name if old else "", state.name)]


def run_comment(action, issue, actor):
    text = html.escape(smart(action["body"], issue))
    IssueComment.objects.create(
        issue=issue, project_id=issue.project_id, workspace_id=issue.workspace_id, actor=actor,
        comment_html=f"<p>{text}</p>", comment_stripped=text, created_by=actor,
    )
    return "comment added", [_event("comment_added", issue, actor, "comment")]


def run_add_label(action, issue, actor):
    label = None
    if action.get("label_id"):
        label = Label.objects.filter(project_id=issue.project_id, pk=action["label_id"]).first()
    else:
        name = str(action["label_name"]).strip()[:255]
        label = Label.objects.filter(project_id=issue.project_id, name__iexact=name).first() or Label.objects.create(
            project_id=issue.project_id, workspace_id=issue.workspace_id, name=name, color="#6B7280"
        )
    if label is None:
        raise ActionError("The label no longer exists.")
    if IssueLabel.objects.filter(issue=issue, label=label).exists():
        return "already labelled", []
    IssueLabel.objects.create(issue=issue, label=label, project_id=issue.project_id, workspace_id=issue.workspace_id)
    record_activity(issue, actor, "labels", "", label.name, comment=f"automation added the label {label.name}", verb="created")
    return f"label {label.name}", [_event("field_changed", issue, actor, "labels", "", label.name)]


def run_notify(action, issue, actor):
    ids = {str(u) for u in action.get("user_ids") or []}
    to = action.get("to") or []
    if "assignees" in to:
        ids |= {str(u) for u in IssueAssignee.objects.filter(issue=issue).values_list("assignee_id", flat=True)}
    if "reporter" in to and issue.created_by_id:
        ids.add(str(issue.created_by_id))
    members = list(ProjectMember.objects.filter(project_id=issue.project_id, member_id__in=ids, is_active=True).values_list("member_id", flat=True))
    text = smart(action["message"], issue)[:500]
    issue_data = {
        "id": str(issue.id), "name": issue.name, "identifier": issue.project.identifier, "sequence_id": issue.sequence_id,
        "state_name": issue.state.name if issue.state_id else "", "state_group": issue.state.group if issue.state_id else "",
    }
    activity = {"id": None, "verb": "updated", "field": "automation", "actor": None, "new_value": text, "old_value": "",
                "issue_comment": "", "old_identifier": None, "new_identifier": None,
                "activity_time": timezone.now().isoformat()}
    Notification.objects.bulk_create(
        [
            Notification(
                workspace_id=issue.workspace_id, project_id=issue.project_id, sender="in_app:issue_activities:automation",
                triggered_by_id=None, receiver_id=m, entity_identifier=issue.id, entity_name="issue", title=text,
                data={"issue": issue_data, "issue_activity": activity},
            )
            for m in members
        ]
    )
    return f"notified {len(members)}", []


def run_create_subitem(action, issue, actor):
    from plane.workitems.types import enable_type, workspace_type

    sub_type = workspace_type(issue.workspace, "Sub-task")
    enable_type(issue.project, sub_type)
    priority = action.get("priority") if action.get("priority") in PRIORITIES else "none"
    child = Issue.objects.create(
        name=smart(action["title"], issue)[:255], parent=issue, project_id=issue.project_id,
        workspace_id=issue.workspace_id, priority=priority, type=sub_type, created_by=actor,
    )
    return f"created {issue.project.identifier}-{child.sequence_id}", [_event("item_created", child, actor)]


def run_slack(action, issue, actor):
    from plane.slackbridge import messages
    from plane.slackbridge.models import SlackChannelHook
    from plane.slackbridge.tasks import send_slack_message

    hook = SlackChannelHook.objects.filter(project_id=issue.project_id, pk=action["hook_id"], is_active=True).first()
    if hook is None:
        raise ActionError("The Slack hook is missing or turned off.")
    text = smart(action["text"], issue)
    payload = {"text": f"{messages.escape(text)}\n<{messages.issue_url(issue)}|{messages.issue_key(issue)}>"}
    send_slack_message.delay(str(hook.pk), payload)
    return f"sent to {hook.name}", []


RUNNERS = {
    "set_field": run_set_field,
    "assign": run_assign,
    "transition": run_transition,
    "comment": run_comment,
    "add_label": run_add_label,
    "notify": run_notify,
    "create_subitem": run_create_subitem,
    "slack": run_slack,
}
