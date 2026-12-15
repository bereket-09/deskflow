# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Rule matching and execution.

Loop protection, three layers: a rule never runs twice in one chain of cascading events, a chain is at most
MAX_DEPTH rules deep, and one rule runs on one item at most RATE_LIMIT times a minute."""

import logging
from datetime import timedelta

from django.utils import timezone

from plane.automation import actions as act
from plane.automation.models import (
    COMMENT_ADDED,
    FIELD_CHANGED,
    ITEM_CREATED,
    SCHEDULED,
    STATUS_TRANSITIONED,
    AutomationRule,
    AutomationRun,
)
from plane.db.models import Issue, IssueActivity, IssueAssignee, ProjectMember

logger = logging.getLogger(__name__)

MAX_DEPTH = 3
RATE_LIMIT = 5
SCHEDULED_BATCH = 200

ALIASES = {"assignees": "assignee", "labels": "label", "target_date": "due_date", "state": "status"}


def norm(field):
    field = str(field or "").strip().lower().replace(" ", "_")
    return ALIASES.get(field, field)


def events_from_activities(activities):
    """Turn history rows into trigger events."""
    out = []
    for a in activities:
        base = {"issue_id": str(a.issue_id), "actor_id": str(a.actor_id) if a.actor_id else None}
        if a.verb == "created" and a.field in (None, "", "issue"):
            out.append({**base, "trigger": ITEM_CREATED, "field": None, "old": None, "new": None})
        elif a.field == "comment":
            if a.verb == "created":
                out.append({**base, "trigger": COMMENT_ADDED, "field": "comment", "old": None, "new": None})
        elif a.field:
            ev = {**base, "field": a.field, "old": a.old_value, "new": a.new_value, "new_ref": str(a.new_identifier or "")}
            if a.field == "state":
                out.append({**ev, "trigger": STATUS_TRANSITIONED, "old_id": str(a.old_identifier or ""), "new_id": str(a.new_identifier or "")})
            out.append({**ev, "trigger": FIELD_CHANGED})
    return out


def is_customer(project_id, user_id):
    """A customer is someone who is a Guest on the board (how the fork models Jira's customer accounts)."""
    if not user_id:
        return False
    return ProjectMember.objects.filter(project_id=project_id, member_id=user_id, role=5, is_active=True).exists()


def who_matches(cfg, event, issue):
    """Optional people filters (Jira: "assignee is in customers", "comment author is a customer")."""
    if cfg.get("author_is") == "customer" and not is_customer(issue.project_id, event.get("actor_id")):
        return False
    if cfg.get("assignee_is") == "customer":
        new_ref = event.get("new_ref")
        if new_ref:  # a person was added: that person must be a customer
            return is_customer(issue.project_id, new_ref)
        ids = IssueAssignee.objects.filter(issue=issue).values_list("assignee_id", flat=True)
        return any(is_customer(issue.project_id, i) for i in ids)
    return True


def trigger_matches(rule, event, issue=None):
    if rule.trigger != event["trigger"]:
        return False
    cfg = rule.trigger_config or {}
    if issue is not None and not who_matches(cfg, event, issue):
        return False
    if rule.trigger == FIELD_CHANGED:
        wanted = cfg.get("fields") or ([cfg["field"]] if cfg.get("field") else [])
        return not wanted or norm(event.get("field")) in {norm(f) for f in wanted}
    if rule.trigger == STATUS_TRANSITIONED:
        frm, to = cfg.get("from_state_id"), cfg.get("to_state_id")
        if frm and str(frm) != event.get("old_id", str(frm)):
            return False
        if to and str(to) != event.get("new_id", str(to)):
            return False
    return True


def conditions_met(rule, issue):
    """The rule's JQL must match the item. Empty JQL matches everything."""
    jql = (rule.jql or "").strip()
    if not jql:
        return True
    from plane.jql.compiler import compile_jql

    user = rule.actor or rule.created_by
    compiled = compile_jql(jql, rule.workspace, user, visible_project_ids=[rule.project_id])
    return compiled.queryset.filter(pk=issue.pk).exists()


def _log(rule, issue, status, message, results=(), depth=0):
    run = AutomationRun.objects.create(
        rule=rule, issue=issue, project_id=rule.project_id, workspace_id=rule.workspace_id,
        status=status, message=message[:2000], results=list(results), depth=depth,
    )
    if status != AutomationRun.SKIPPED:
        AutomationRule.objects.filter(pk=rule.pk).update(run_count=rule.run_count + 1, last_run_at=timezone.now())
    return run


def execute_rule(rule, issue, depth=0, chain=()):
    """Check conditions, run the actions, log it. Returns the events produced by the actions."""
    recent = AutomationRun.objects.filter(
        rule=rule, issue=issue, created_at__gte=timezone.now() - timedelta(minutes=1)
    ).count()
    if recent >= RATE_LIMIT:
        _log(rule, issue, AutomationRun.SKIPPED, f"Stopped: ran {RATE_LIMIT} times on this item in a minute.", depth=depth)
        return []
    try:
        if not conditions_met(rule, issue):
            _log(rule, issue, AutomationRun.SKIPPED, "Conditions did not match.", depth=depth)
            return []
    except Exception as exc:  # a bad JQL must not stop other rules
        _log(rule, issue, AutomationRun.FAILED, f"Condition error: {str(exc)[:300]}", depth=depth)
        return []
    actor = rule.actor or rule.created_by
    results, produced = [], []
    status, message = AutomationRun.SUCCESS, "Done."
    for action in rule.actions or []:
        issue.refresh_from_db()
        try:
            detail, events = act.RUNNERS[action["type"]](action, issue, actor)
            results.append({"action": action["type"], "ok": True, "detail": detail})
            produced.extend(events)
        except Exception as exc:
            logger.warning("automation rule %s action %s failed: %s", rule.id, action.get("type"), exc)
            results.append({"action": action.get("type"), "ok": False, "detail": str(exc)[:300]})
            status, message = AutomationRun.FAILED, f"{action.get('type')} failed: {str(exc)[:300]}"
            break
    _log(rule, issue, status, message, results, depth)
    return produced


def handle_event(event, depth=0, chain=()):
    """Run every enabled rule in the item's project that this event triggers; cascade what they changed."""
    issue = Issue.issue_objects.select_related("project", "workspace", "state").filter(pk=event["issue_id"]).first()
    if issue is None:
        return 0
    ran = 0
    rules = AutomationRule.objects.filter(project_id=issue.project_id, is_enabled=True, trigger=event["trigger"]).select_related(
        "actor", "created_by", "project", "workspace"
    )
    for rule in rules:
        if str(rule.id) in chain or not trigger_matches(rule, event, issue):
            continue
        if depth >= MAX_DEPTH:
            _log(rule, issue, AutomationRun.SKIPPED, f"Stopped: rules triggered {MAX_DEPTH} levels deep.", depth=depth)
            continue
        ran += 1
        for follow in execute_rule(rule, issue, depth, chain):
            ran += handle_event(follow, depth + 1, (*chain, str(rule.id)))
    return ran


def process_activities(issue_id, epoch):
    activities = list(IssueActivity.objects.filter(issue_id=issue_id, epoch=epoch))
    ran = 0
    for event in events_from_activities(activities):
        ran += handle_event(event)
    return ran


def schedule_due(rule, now):
    cfg = rule.trigger_config or {}
    every = cfg.get("every", "day")
    last = rule.last_scheduled_at
    if every == "hour":
        return last is None or now - last >= timedelta(minutes=59)
    hour = int(cfg.get("at_hour", 9))
    if now.hour != hour and not (last is None and now.hour > hour):
        return False
    gap = timedelta(days=7 if every == "week" else 1) - timedelta(minutes=30)
    if every == "week" and now.weekday() != int(cfg.get("weekday", 0)):
        return False
    return last is None or now - last >= gap


def run_scheduled(now=None):
    """Called every few minutes: run the due scheduled rules on the items their JQL finds."""
    from plane.jql.compiler import compile_jql

    now = now or timezone.now()
    total = 0
    for rule in AutomationRule.objects.filter(trigger=SCHEDULED, is_enabled=True).select_related(
        "actor", "created_by", "project", "workspace"
    ):
        if not schedule_due(rule, now):
            continue
        AutomationRule.objects.filter(pk=rule.pk).update(last_scheduled_at=now)
        try:
            qs = compile_jql(rule.jql or "", rule.workspace, rule.actor or rule.created_by,
                             visible_project_ids=[rule.project_id]).queryset
        except Exception as exc:
            _log(rule, None, AutomationRun.FAILED, f"JQL error: {str(exc)[:300]}")
            continue
        ids = list(qs.values_list("id", flat=True)[:SCHEDULED_BATCH])
        for issue in Issue.issue_objects.filter(pk__in=ids).select_related("project", "workspace", "state"):
            total += 1
            execute_rule_without_conditions(rule, issue)
    return total


def execute_rule_without_conditions(rule, issue):
    """Scheduled rules already used their JQL to pick the items, so skip the per-item condition check."""
    saved, rule.jql = rule.jql, ""
    try:
        return execute_rule(rule, issue)
    finally:
        rule.jql = saved
