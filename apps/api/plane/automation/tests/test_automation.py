# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from datetime import timedelta

import pytest
from django.utils import timezone

from plane.automation import engine
from plane.automation.models import AutomationRule, AutomationRun
from plane.db.models import Issue, IssueActivity, IssueAssignee, IssueComment, IssueLabel, Notification
from plane.workflows.models import Workflow

from .conftest import client_for


def rules_url(w, suffix=""):
    return f"/api/automation/workspaces/{w['ws'].slug}/projects/{w['project'].id}/rules/{suffix}"


def make_rule(w, trigger, actions, jql="", config=None, name="r"):
    return AutomationRule.objects.create(
        project=w["project"], workspace=w["ws"], name=name, trigger=trigger, trigger_config=config or {}, jql=jql,
        actions=actions, actor=w["admin"], created_by=w["admin"],
    )


def activity(issue, actor, field=None, verb="updated", old="", new="", epoch=1, **kw):
    return IssueActivity.objects.create(
        issue=issue, project=issue.project, workspace=issue.workspace, actor=actor, verb=verb, field=field,
        old_value=old, new_value=new, epoch=epoch, **kw
    )


@pytest.fixture
def issue(world):
    item = Issue.objects.create(name="Server down", project=world["project"], workspace=world["ws"], state=world["todo"])
    Issue.objects.filter(pk=item.pk).update(created_by=world["member"])
    item.refresh_from_db()
    return item


@pytest.mark.django_db
def test_rule_api_permissions_and_validation(world):
    admin, member = client_for(world["admin"]), client_for(world["member"])
    body = {"name": "Urgent", "trigger": "item_created", "actions": [{"type": "set_field", "field": "priority", "value": "urgent"}]}
    assert member.post(rules_url(world), body, format="json").status_code == 403
    r = admin.post(rules_url(world), body, format="json")
    assert r.status_code == 201
    assert len(member.get(rules_url(world)).data) == 1
    assert client_for(world["outsider"]).get(rules_url(world)).status_code == 404
    for bad in (
        {**body, "trigger": "nope"},
        {**body, "actions": []},
        {**body, "actions": [{"type": "set_field", "field": "priority", "value": "huge"}]},
        {**body, "actions": [{"type": "slack", "hook_id": "00000000-0000-0000-0000-000000000000", "text": "x"}]},
        {**body, "jql": "priority ="},
        {**body, "trigger": "scheduled"},
    ):
        assert admin.post(rules_url(world), bad, format="json").status_code == 400, bad
    rid = r.data["id"]
    assert admin.patch(rules_url(world, f"{rid}/"), {"is_enabled": False}, format="json").data["is_enabled"] is False
    assert admin.delete(rules_url(world, f"{rid}/")).status_code == 204


@pytest.mark.django_db
def test_item_created_rule_runs_actions_and_logs(world, issue):
    make_rule(world, "item_created", [
        {"type": "set_field", "field": "priority", "value": "urgent"},
        {"type": "assign", "to": "user", "user_id": str(world["member"].id)},
        {"type": "add_label", "label_id": str(world["label"].id)},
        {"type": "comment", "body": "Auto: {{issue.key}} is {{issue.priority}}"},
        {"type": "notify", "to": ["reporter"], "message": "New item {{issue.key}}"},
        {"type": "create_subitem", "title": "Triage {{issue.key}}"},
    ])
    activity(issue, world["member"], verb="created", comment="created the issue")
    assert engine.process_activities(issue.id, 1) == 1
    issue.refresh_from_db()
    assert issue.priority == "urgent"
    assert IssueAssignee.objects.filter(issue=issue, assignee=world["member"]).exists()
    assert IssueLabel.objects.filter(issue=issue, label=world["label"]).exists()
    assert "APP-%d is urgent" % issue.sequence_id in IssueComment.objects.get(issue=issue).comment_stripped
    assert Notification.objects.filter(receiver=world["member"], entity_identifier=issue.id).count() == 1
    assert Issue.objects.filter(parent=issue, name__startswith="Triage APP-").exists()
    run = AutomationRun.objects.get(issue=issue)
    assert run.status == "success" and [r["ok"] for r in run.results] == [True] * 6


@pytest.mark.django_db
def test_jql_condition_gates_the_rule(world, issue):
    make_rule(world, "item_created", [{"type": "set_field", "field": "priority", "value": "high"}], jql="priority = urgent")
    activity(issue, world["member"], verb="created")
    engine.process_activities(issue.id, 1)
    issue.refresh_from_db()
    assert issue.priority == "none"
    assert AutomationRun.objects.get().status == "skipped"
    Issue.objects.filter(pk=issue.pk).update(priority="urgent")
    engine.process_activities(issue.id, 1)
    issue.refresh_from_db()
    assert issue.priority == "high"


@pytest.mark.django_db
def test_status_transition_trigger_matches_target_state(world, issue):
    make_rule(world, "status_transitioned", [{"type": "comment", "body": "closed"}],
              config={"to_state_id": str(world["done"].id)})
    activity(issue, world["member"], "state", old="Todo", new="Todo", old_identifier=world["todo"].id,
             new_identifier=world["todo"].id)
    engine.process_activities(issue.id, 1)
    assert not IssueComment.objects.filter(issue=issue).exists()
    IssueActivity.objects.all().delete()
    activity(issue, world["member"], "state", old="Todo", new="Done", old_identifier=world["todo"].id,
             new_identifier=world["done"].id)
    engine.process_activities(issue.id, 1)
    assert IssueComment.objects.filter(issue=issue, comment_stripped="closed").exists()


@pytest.mark.django_db
def test_transition_action_respects_the_workflow(world, issue):
    Workflow.objects.create(project=world["project"], is_enabled=True)  # no transitions: nothing is allowed
    make_rule(world, "item_created", [{"type": "transition", "state_id": str(world["done"].id)}])
    activity(issue, world["member"], verb="created")
    engine.process_activities(issue.id, 1)
    issue.refresh_from_db()
    assert issue.state_id == world["todo"].id
    run = AutomationRun.objects.get()
    assert run.status == "failed" and "Workflow" in run.message


@pytest.mark.django_db
def test_loop_protection_self_trigger_runs_once(world, issue):
    make_rule(world, "comment_added", [{"type": "comment", "body": "again"}], name="echo")
    activity(issue, world["member"], "comment", verb="created")
    engine.process_activities(issue.id, 1)
    assert IssueComment.objects.filter(issue=issue).count() == 1
    assert AutomationRun.objects.count() == 1


@pytest.mark.django_db
def test_loop_protection_ping_pong_between_two_rules(world, issue):
    make_rule(world, "field_changed", [{"type": "set_field", "field": "name", "value": "A"}],
              config={"field": "priority"}, name="a")
    make_rule(world, "field_changed", [{"type": "set_field", "field": "priority", "value": "low"}],
              config={"field": "name"}, name="b")
    Issue.objects.filter(pk=issue.pk).update(priority="urgent")
    activity(issue, world["member"], "priority", old="none", new="urgent")
    engine.process_activities(issue.id, 1)
    assert AutomationRun.objects.count() == 2  # a then b; b's change cannot re-trigger a


@pytest.mark.django_db
def test_rate_limit_skips_after_five_runs_a_minute(world, issue):
    rule = make_rule(world, "item_created", [{"type": "set_field", "field": "priority", "value": "low"}])
    for _ in range(7):
        engine.execute_rule(rule, issue)
    statuses = list(AutomationRun.objects.order_by("created_at").values_list("status", flat=True))
    assert statuses.count("skipped") >= 2 and len(statuses) == 7


@pytest.mark.django_db
def test_scheduled_rule_acts_on_jql_matches_once_per_day(world, issue):
    other = Issue.objects.create(name="Fine", project=world["project"], workspace=world["ws"], priority="low")
    Issue.objects.filter(pk=issue.pk).update(priority="urgent")
    rule = make_rule(world, "scheduled", [{"type": "comment", "body": "Still open"}], jql="priority = urgent",
                     config={"every": "day", "at_hour": 9})
    now = timezone.now().replace(hour=9, minute=2)
    assert engine.run_scheduled(now) == 1
    assert IssueComment.objects.filter(issue=issue).count() == 1 and not IssueComment.objects.filter(issue=other).exists()
    assert engine.run_scheduled(now + timedelta(minutes=5)) == 0
    assert engine.run_scheduled(now + timedelta(days=1)) == 1
    rule.refresh_from_db()
    assert rule.run_count == 2


@pytest.mark.django_db
def test_run_log_api_and_manual_run(world, issue):
    admin = client_for(world["admin"])
    rule = make_rule(world, "item_created", [{"type": "comment", "body": "hi"}])
    r = admin.post(rules_url(world, f"{rule.id}/run/"), {"issue_id": str(issue.id)}, format="json")
    assert r.status_code == 200 and r.data["status"] == "success"
    runs = client_for(world["member"]).get(f"/api/automation/workspaces/{world['ws'].slug}/projects/{world['project'].id}/runs/")
    assert runs.data["total"] == 1 and runs.data["results"][0]["issue_key"].startswith("APP-")
