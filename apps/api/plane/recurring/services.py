# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Creating the work items of recurring rules, once per period."""

# Python imports
import json
import logging
import uuid

# Django imports
from django.core.serializers.json import DjangoJSONEncoder
from django.db import IntegrityError, transaction
from django.utils import timezone

# Module imports
from plane.recurring import schedule
from plane.recurring.models import RecurringRule, RecurringRun

logger = logging.getLogger(__name__)


def template_payload(rule):
    """The body the normal work item creation path takes."""
    data = {
        "name": rule.title,
        "description_html": rule.description_html or "<p></p>",
        "priority": rule.priority or "none",
        "assignee_ids": [str(a) for a in rule.assignee_ids or []],
        "label_ids": [str(label) for label in rule.label_ids or []],
    }
    if rule.state_id:
        data["state_id"] = str(rule.state_id)
    if rule.type_id:
        data["type_id"] = str(rule.type_id)
    if rule.estimate_point_id:
        data["estimate_point"] = str(rule.estimate_point_id)
    return data


def actor_of(rule):
    """The user the new items are created as: the rule's creator."""
    return rule.created_by or rule.project.created_by


def active_sprint(project_id):
    from plane.agile import services as agile
    from plane.agile.models import ACTIVE

    for cycle, status in agile.open_cycles(project_id):
        if status == ACTIVE:
            return cycle
    return None


def create_item(rule, actor=None):
    """Create the work item through the same serializer and activity tasks the web app uses."""
    from crum import impersonate

    from plane.app.serializers import IssueCreateSerializer
    from plane.bgtasks.issue_activities_task import issue_activity
    from plane.db.models import CycleIssue, Issue
    from plane.workitems.activity import record_activity

    actor = actor or actor_of(rule)
    project = rule.project
    payload = template_payload(rule)
    with impersonate(actor):
        serializer = IssueCreateSerializer(
            data=payload,
            context={
                "project_id": project.id,
                "workspace_id": project.workspace_id,
                "default_assignee_id": project.default_assignee_id,
            },
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        issue = Issue.objects.get(pk=serializer.data["id"])
    if actor is not None and issue.created_by_id != actor.id:
        Issue.objects.filter(pk=issue.pk).update(created_by=actor)
        issue.created_by = actor

    if rule.add_to_active_sprint:
        cycle = active_sprint(project.id)
        if cycle is not None:
            CycleIssue.objects.create(cycle=cycle, issue=issue, project_id=project.id, workspace_id=project.workspace_id)
            record_activity(issue, actor, "sprint", "", cycle.name, verb="created", comment=f"added to {cycle.name}")

    record_activity(issue, actor, "recurring", "", rule.name, verb="created", comment=f"created by recurring rule {rule.name}")
    issue_activity.delay(
        type="issue.activity.created",
        requested_data=json.dumps(payload, cls=DjangoJSONEncoder),
        actor_id=str(actor.id) if actor else None,
        issue_id=str(issue.id),
        project_id=str(project.id),
        current_instance=None,
        epoch=int(timezone.now().timestamp()),
        notification=True,
    )
    return issue


def run_period(rule, period_key, actor=None):
    """Create the item for one period unless it already exists. Returns the issue or None when already done."""
    try:
        with transaction.atomic():
            run = RecurringRun.objects.create(
                rule=rule, period_key=period_key, project_id=rule.project_id, workspace_id=rule.workspace_id
            )
    except IntegrityError:
        return None
    try:
        with transaction.atomic():
            issue = create_item(rule, actor)
    except Exception as exc:  # a broken template must not stop the other rules
        logger.exception("recurring: rule %s failed", rule.pk)
        detail = getattr(exc, "detail", None)
        run.error = str(detail if detail is not None else exc)[:1000]
        run.save(update_fields=["error", "updated_at"])
        return None
    run.issue = issue
    run.save(update_fields=["issue", "updated_at"])
    return issue


def advance(rule, now=None):
    now = now or timezone.now()
    rule.last_run_at = now
    rule.next_run_at = schedule.next_run(rule, now) if rule.is_enabled else None
    rule.save(update_fields=["last_run_at", "next_run_at", "updated_at"])


def refresh_next_run(rule, now=None):
    """Recompute the next run after the rule was created or changed."""
    now = now or timezone.now()
    rule.next_run_at = schedule.next_run(rule, now) if rule.is_enabled else None
    rule.save(update_fields=["next_run_at", "updated_at"])


def run_now(rule, actor):
    """"Run now": create an item right away without using up the scheduled period."""
    issue = run_period(rule, f"manual:{uuid.uuid4().hex[:12]}", actor)
    if issue is not None:
        rule.last_run_at = timezone.now()
        rule.save(update_fields=["last_run_at", "updated_at"])
    return issue


def run_due(now=None):
    """Create the item of every rule whose time has come. Safe to run any number of times."""
    now = now or timezone.now()
    created = 0
    due = RecurringRule.objects.filter(is_enabled=True, next_run_at__isnull=False, next_run_at__lte=now).values_list(
        "id", flat=True
    )
    for rule_id in list(due):
        with transaction.atomic():
            rule = (
                RecurringRule.objects.select_for_update(of=("self",))
                .select_related("project", "created_by")
                .filter(pk=rule_id, is_enabled=True, next_run_at__lte=now)
                .first()
            )
            if rule is None:  # another worker got there first
                continue
            tz = schedule.zone(rule.timezone)
            period = rule.next_run_at.astimezone(tz).date().isoformat()
            if run_period(rule, period) is not None:
                created += 1
            advance(rule, now)
    return created
