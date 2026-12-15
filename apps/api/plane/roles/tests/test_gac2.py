# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Granular access control, round 2: field rules and restricted items on the external /api/v1 API and bulk endpoints,
hidden-field query leaks, the "assignees and reporter can see" option, built-in role field rules, and the places a
restricted item used to leak (counts, activity feeds, relations, realtime events, Slack, timesheet)."""

import json
from unittest.mock import MagicMock, patch

import pytest
from django.test import override_settings
from rest_framework.test import APIClient

from plane.db.models import (
    APIToken,
    Cycle,
    CycleIssue,
    Issue,
    IssueActivity,
    IssueAssignee,
    IssueRelation,
    Module,
    ModuleIssue,
)
from plane.roles.models import BuiltinRoleRules, ItemRestriction
from plane.roles.restrictions import allowed_audience
from plane.roles.tests.conftest import client_for, grant

pytestmark = pytest.mark.django_db

SECRET = "TOPSECRET-name"


def proj(w):
    return f"/api/workspaces/{w['ws'].slug}/projects/{w['project'].id}"


def v1(w):
    return f"/api/v1/workspaces/{w['ws'].slug}/projects/{w['project'].id}"


def key_client(user):
    token = APIToken.objects.create(user=user, workspace=None)
    client = APIClient()
    client.credentials(HTTP_X_API_KEY=token.token)
    return client


def restrict(w, issue=None, users=(), roles=(), involved=True):
    return ItemRestriction.objects.create(
        issue=issue or w["issue"], project=w["project"], workspace=w["ws"],
        allowed_users=[u.id for u in users], allowed_roles=[r.id for r in roles], allow_involved=involved,
    )


def set_rules(w, **rules):
    w["role"].field_rules = rules
    w["role"].save()


def rows_of(response):
    data = response.json()
    return data.get("results", data) if isinstance(data, dict) else data


# ---- 2. external API ---------------------------------------------------------------------------------------------

def test_api_key_restricted_item_hidden_from_list_detail_and_sub_resources(world):
    restrict(world, users=[world["plain"]])
    iid = str(world["issue"].id)
    holder, plain = key_client(world["holder"]), key_client(world["plain"])
    assert iid not in {r["id"] for r in rows_of(holder.get(f"{v1(world)}/issues/"))}
    assert iid in {r["id"] for r in rows_of(plain.get(f"{v1(world)}/issues/"))}
    assert holder.get(f"{v1(world)}/issues/{iid}/").status_code == 404
    assert plain.get(f"{v1(world)}/issues/{iid}/").status_code == 200
    for tail in ("comments/", "links/", "activities/", "issue-attachments/"):
        assert holder.get(f"{v1(world)}/issues/{iid}/{tail}").status_code == 404, tail
        assert plain.get(f"{v1(world)}/issues/{iid}/{tail}").status_code == 200, tail
    assert holder.post(f"{v1(world)}/issues/{iid}/comments/", {"comment_html": "<p>x</p>"}, format="json").status_code == 404


def test_api_key_readonly_and_hidden_fields(world):
    grant(world, "edit_any_item", "create_items")
    set_rules(world, priority="readonly", story_points="hidden")
    holder = key_client(world["holder"])
    url = f"{v1(world)}/issues/{world['issue'].id}/"
    r = holder.patch(url, {"priority": "high"}, format="json")
    assert r.status_code == 403 and "Priority" in str(r.json())
    assert holder.post(f"{v1(world)}/issues/", {"name": "n", "priority": "high"}, format="json").status_code == 403
    assert holder.patch(url, {"name": "renamed"}, format="json").status_code == 200
    world["issue"].refresh_from_db()
    assert world["issue"].priority == "none" and world["issue"].name == "renamed"
    body = holder.get(url).json()
    assert "estimate_point" not in body and "priority" in body
    assert key_client(world["plain"]).patch(url, {"priority": "high"}, format="json").status_code == 200


# ---- 2. bulk endpoints, intake, drafts, sub-issues, relations --------------------------------------------------

def test_bulk_dates_respects_readonly_dates(world):
    grant(world, "edit_any_item")
    set_rules(world, dates="readonly")
    r = client_for(world["holder"]).post(
        f"{proj(world)}/issue-dates/", {"updates": [{"id": str(world["issue"].id), "start_date": "2026-12-01"}]}, format="json"
    )
    assert r.status_code == 403
    world["issue"].refresh_from_db()
    assert world["issue"].start_date is None


def test_bulk_delete_skips_restricted_items(world):
    other = Issue.objects.create(name="Other", project=world["project"], workspace=world["ws"])
    restrict(world, users=[world["plain"]])
    ids = [str(world["issue"].id), str(other.id)]
    # padmin is a project admin so may see both; a holder with delete rights must only reach the visible one
    grant(world, "delete_items")
    holder = client_for(world["holder"])
    holder.delete(f"{proj(world)}/bulk-delete-issues/", {"issue_ids": ids}, format="json")
    assert Issue.objects.filter(pk=world["issue"].id).exists()
    assert not Issue.objects.filter(pk=other.id).exists()


def test_sub_issue_and_relation_creation_need_edit_rights_and_skip_hidden(world):
    parent = Issue.objects.create(name="Parent", project=world["project"], workspace=world["ws"])
    restrict(world, users=[world["plain"]])
    holder = client_for(world["holder"])
    grant(world, "edit_any_item")
    holder.post(f"{proj(world)}/issues/{parent.id}/sub-issues/", {"sub_issue_ids": [str(world["issue"].id)]}, format="json")
    world["issue"].refresh_from_db()
    assert world["issue"].parent_id is None
    holder.post(
        f"{proj(world)}/issues/{parent.id}/issue-relation/",
        {"relation_type": "blocked_by", "issues": [str(world["issue"].id)]}, format="json",
    )
    assert not IssueRelation.objects.filter(issue_id=world["issue"].id).exists()
    assert not IssueRelation.objects.filter(related_issue_id=world["issue"].id).exists()
    # a role without "edit any item" cannot re-parent items that are not its own
    grant(world)
    other = Issue.objects.create(name="Other", project=world["project"], workspace=world["ws"])
    r = holder.post(f"{proj(world)}/issues/{parent.id}/sub-issues/", {"sub_issue_ids": [str(other.id)]}, format="json")
    assert r.status_code == 403
    other.refresh_from_db()
    assert other.parent_id is None


def test_draft_with_readonly_priority_is_refused(world):
    grant(world, "create_items")
    set_rules(world, priority="readonly")
    r = client_for(world["holder"]).post(
        f"/api/workspaces/team/draft-issues/",
        {"name": "Draft", "priority": "urgent", "project_id": str(world["project"].id)}, format="json",
    )
    assert r.status_code == 403


def test_deleted_issues_list_does_not_leak_restricted_ids(world):
    restrict(world, users=[world["plain"]])
    Issue.objects.filter(pk=world["issue"].id).update(archived_at="2026-12-01")
    url = f"{proj(world)}/deleted-issues/"
    assert str(world["issue"].id) not in client_for(world["holder"]).get(url).json()
    assert str(world["issue"].id) in client_for(world["plain"]).get(url).json()


# ---- 1. hidden fields in group-by / sort / filter -------------------------------------------------------------------

def test_hidden_priority_cannot_be_used_to_group_sort_or_filter(world):
    grant(world, "edit_any_item")
    set_rules(world, priority="hidden")
    Issue.objects.filter(pk=world["issue"].id).update(priority="urgent")
    holder, plain = client_for(world["holder"]), client_for(world["plain"])
    grouped = holder.get(f"{proj(world)}/issues/?group_by=priority&order_by=-priority").json()
    assert "urgent" not in json.dumps(grouped)
    # filtering by the hidden value must not narrow the list (that would reveal which items are urgent)
    assert world["issue"].id and len(rows_of(holder.get(f"{proj(world)}/issues/?priority=low"))) == len(
        rows_of(holder.get(f"{proj(world)}/issues/"))
    )
    assert "urgent" in json.dumps(plain.get(f"{proj(world)}/issues/?group_by=priority").json())


# ---- 3. timesheet ---------------------------------------------------------------------------------------------------

def _log(w, user, issue=None):
    from plane.timetracking.models import WorkLog
    from django.utils import timezone

    return WorkLog.objects.create(
        issue=issue or w["issue"], project=w["project"], workspace=w["ws"], user=user, minutes=60,
        started_at=timezone.now(),
    )


def test_timesheet_honours_time_tracking_field_rule(world):
    _log(world, world["holder"])
    url = "/api/time/workspaces/team/timesheet/"
    holder = client_for(world["holder"])
    assert holder.get(url).json()["entries"]
    set_rules(world, time_tracking="readonly")
    assert holder.get(url).json()["entries"]  # read-only still shows the work log
    set_rules(world, time_tracking="hidden")
    body = holder.get(url).json()
    assert body["entries"] == [] and (body.get("totals") or {}).get("minutes", 0) == 0
    assert holder.get(url + "?export=csv").content.decode().count("\n") <= 1
    assert client_for(world["plain"]).get(url).json()["entries"]


def test_timesheet_hides_logs_of_restricted_items(world):
    _log(world, world["plain"])
    restrict(world, users=[world["plain"]])
    url = "/api/time/workspaces/team/timesheet/"
    assert client_for(world["holder"]).get(url).json()["entries"] == []
    assert client_for(world["plain"]).get(url).json()["entries"]


# ---- 4. leak audit ------------------------------------------------------------------------------------------------------

@pytest.fixture
def secret_world(world):
    """A restricted item inside a cycle and a module, plus a visible parent, relation partner and an activity."""
    w = world
    secret = Issue.objects.create(name=SECRET, project=w["project"], workspace=w["ws"], created_by=w["padmin"])
    Issue.objects.filter(pk=secret.pk).update(parent=w["issue"])
    visible = Issue.objects.create(name="Visible two", project=w["project"], workspace=w["ws"])
    cycle = Cycle.objects.create(name="Sprint 1", project=w["project"], workspace=w["ws"], owned_by=w["padmin"])
    module = Module.objects.create(name="Mod", project=w["project"], workspace=w["ws"])
    for issue in (secret, visible):
        CycleIssue.objects.create(cycle=cycle, issue=issue, project=w["project"], workspace=w["ws"])
        ModuleIssue.objects.create(module=module, issue=issue, project=w["project"], workspace=w["ws"])
    IssueRelation.objects.create(
        issue=secret, related_issue=visible, relation_type="blocked_by", project=w["project"], workspace=w["ws"]
    )
    IssueActivity.objects.create(
        issue=secret, project=w["project"], workspace=w["ws"], verb="created", field="name",
        comment=f"created {SECRET}", actor=w["padmin"],
    )
    restrict(w, issue=secret, users=[w["plain"]])
    w.update(secret=secret, visible=visible, cycle=cycle, module=module)
    return w


def test_cycle_and_module_counts_ignore_restricted_items(secret_world):
    w = secret_world
    Cycle.objects.create(name="Empty", project=w["project"], workspace=w["ws"], owned_by=w["padmin"])
    cycles = {c["name"]: c for c in rows_of(client_for(w["holder"]).get(f"{proj(w)}/cycles/"))}
    assert cycles["Sprint 1"]["total_issues"] == 1 and cycles["Empty"]["total_issues"] == 0
    mods = rows_of(client_for(w["holder"]).get(f"{proj(w)}/modules/"))
    assert mods[0]["total_issues"] == 1
    assert {c["name"]: c for c in rows_of(client_for(w["plain"]).get(f"{proj(w)}/cycles/"))}["Sprint 1"]["total_issues"] == 2
    progress = client_for(w["holder"]).get(f"{proj(w)}/cycles/{w['cycle'].id}/progress/").json()
    assert progress["total_issues"] == 1


def test_sub_issues_and_relations_of_a_visible_parent_skip_restricted(secret_world):
    w = secret_world
    holder, plain = client_for(w["holder"]), client_for(w["plain"])
    assert SECRET not in holder.get(f"{proj(w)}/issues/{w['issue'].id}/sub-issues/").content.decode()
    assert SECRET in plain.get(f"{proj(w)}/issues/{w['issue'].id}/sub-issues/").content.decode()
    rel = holder.get(f"{proj(w)}/issues/{w['visible'].id}/issue-relation/").content.decode()
    assert SECRET not in rel and str(w["secret"].id) not in rel
    assert str(w["secret"].id) in plain.get(f"{proj(w)}/issues/{w['visible'].id}/issue-relation/").content.decode()


def test_activity_feeds_skip_restricted_items(secret_world):
    w = secret_world
    holder, plain = client_for(w["holder"]), client_for(w["plain"])
    me = f"/api/workspaces/team/user-activity/{w['padmin'].id}/"
    assert SECRET not in holder.get(me).content.decode()
    assert SECRET in client_for(w["plain"]).get(me).content.decode()
    assert SECRET not in holder.get(f"/api/users/me/activities/").content.decode()


def test_search_and_entity_search_skip_restricted_items(secret_world):
    w = secret_world
    holder, plain = client_for(w["holder"]), client_for(w["plain"])
    for url in (
        "/api/workspaces/team/search/?search=TOPSECRET",
        "/api/workspaces/team/entity-search/?query_type=issue&query=TOPSECRET",
    ):
        assert SECRET not in holder.get(url).content.decode(), url
        assert SECRET in plain.get(url).content.decode(), url


@override_settings(REALTIME_ENABLED=True)
def test_realtime_publishes_nothing_for_restricted_items(world):
    from plane.realtime import publisher

    client = MagicMock()
    with patch("plane.settings.redis.redis_instance", return_value=client):
        publisher._client = None
        publisher.publish_now("issue.updated", world["project"].id, world["issue"].id, world["padmin"].id)
        assert client.publish.call_count == 1
        client.reset_mock()
        restrict(world, users=[world["plain"]])
        publisher.publish_now("issue.updated", world["project"].id, world["issue"].id, world["padmin"].id)
        assert client.publish.call_count == 0
    publisher._client = None


def test_slack_channel_never_gets_restricted_items(world):
    from plane.slackbridge import tasks
    from plane.slackbridge.models import SlackChannelHook

    SlackChannelHook.objects.create(
        project=world["project"], workspace=world["ws"], name="chan", webhook_url_encrypted="x", is_active=True,
        events=[tasks.EVENT_STATE_CHANGED],
    )
    activity = IssueActivity.objects.create(
        issue=world["issue"], project=world["project"], workspace=world["ws"], verb="updated", field="state",
        old_value="a", new_value="b", actor=world["padmin"],
    )
    with patch.object(tasks, "send_slack_message") as send:
        tasks.route_activities([activity])
        queued_open = send.delay.call_count
        send.reset_mock()
        restrict(world, users=[world["plain"]])
        tasks.route_activities([activity])
        assert send.delay.call_count == 0
    assert queued_open == 1


# ---- 5. assignees and reporter can see --------------------------------------------------------------------------

def test_assignee_sees_restricted_item_while_involved_option_is_on(world):
    IssueAssignee.objects.create(issue=world["issue"], assignee=world["holder"], project=world["project"], workspace=world["ws"])
    row = restrict(world, users=[world["plain"]])
    iid = str(world["issue"].id)
    url = f"{proj(world)}/issues/{iid}/"
    assert client_for(world["holder"]).get(url).status_code == 200  # assigned: default on
    assert client_for(world["guest"]).get(url).status_code in (403, 404)
    row.allow_involved = False
    row.save()
    assert client_for(world["holder"]).get(url).status_code == 404
    assert client_for(world["plain"]).get(url).status_code == 200  # explicitly allowed
    assert client_for(world["padmin"]).get(url).status_code == 200  # admin
    assert world["holder"].id not in allowed_audience(world["issue"], {world["holder"].id})


def test_reporter_stops_seeing_when_option_is_off(world):
    issue = Issue.objects.create(name="Mine", project=world["project"], workspace=world["ws"])
    Issue.objects.filter(pk=issue.pk).update(created_by=world["holder"])
    row = restrict(world, issue=issue)
    url = f"{proj(world)}/issues/{issue.id}/"
    assert client_for(world["holder"]).get(url).status_code == 200
    row.allow_involved = False
    row.save()
    assert client_for(world["holder"]).get(url).status_code == 404


def test_restriction_api_saves_involved_option(world):
    c = client_for(world["padmin"])
    url = f"/api/roles/workspaces/team/projects/{world['project'].id}/issues/{world['issue'].id}/restriction/"
    r = c.put(url, {"users": [], "roles": [], "allow_involved": False}, format="json")
    assert r.status_code == 200 and r.json()["allow_involved"] is False
    assert ItemRestriction.objects.get(issue=world["issue"]).allow_involved is False
    r = c.put(url, {"users": [], "roles": []}, format="json")
    assert r.json()["allow_involved"] is False  # unchanged when not sent
    assert c.get(url).json()["allow_involved"] is False


# ---- 6. field rules for the built-in Member role --------------------------------------------------------------------

def test_builtin_member_field_rules_apply_workspace_wide(world):
    url = f"{proj(world)}/issues/{world['issue'].id}/"
    plain, wsadmin = client_for(world["plain"]), client_for(world["wsadmin"])
    assert plain.patch(url, {"priority": "high"}, format="json").status_code == 204
    r = wsadmin.put("/api/roles/workspaces/team/builtin-field-rules/", {"base_role": 15, "field_rules": {"priority": "readonly", "dates": "hidden"}}, format="json")
    assert r.status_code == 200 and r.json()["15"] == {"priority": "readonly", "dates": "hidden"}
    resp = plain.patch(url, {"priority": "low"}, format="json")
    assert resp.status_code == 403 and "Priority" in str(resp.json())
    assert "start_date" not in plain.get(url).json()
    perms = plain.get(f"/api/roles/workspaces/team/projects/{world['project'].id}/my-permissions/").json()
    assert perms["fields"] == {"priority": "readonly", "dates": "hidden"}
    # admins are never restricted; guests only follow their own built-in rules
    assert client_for(world["padmin"]).patch(url, {"priority": "high"}, format="json").status_code == 204
    assert client_for(world["guest"]).get(f"/api/roles/workspaces/team/projects/{world['project'].id}/my-permissions/").json()["fields"] == {}
    # a custom role replaces the built-in rules for its holders
    assert client_for(world["holder"]).get(f"/api/roles/workspaces/team/projects/{world['project'].id}/my-permissions/").json()["fields"] == {}


def test_builtin_field_rules_need_a_workspace_admin_and_valid_fields(world):
    url = "/api/roles/workspaces/team/builtin-field-rules/"
    assert client_for(world["plain"]).put(url, {"base_role": 15, "field_rules": {}}, format="json").status_code == 403
    admin = client_for(world["wsadmin"])
    assert admin.put(url, {"base_role": 20, "field_rules": {}}, format="json").status_code == 400
    assert admin.put(url, {"base_role": 15, "field_rules": {"nope": "hidden"}}, format="json").status_code == 400
    assert admin.get(url).json() == {"15": {}, "5": {}}


def test_builtin_guest_field_rules_apply_to_guests_only(world):
    url = "/api/roles/workspaces/team/builtin-field-rules/"
    perms = f"/api/roles/workspaces/team/projects/{world['project'].id}/my-permissions/"
    r = client_for(world["wsadmin"]).put(url, {"base_role": 5, "field_rules": {"priority": "hidden"}}, format="json")
    assert r.status_code == 200 and r.json()["5"] == {"priority": "hidden"}
    assert client_for(world["guest"]).get(perms).json()["fields"] == {"priority": "hidden"}
    assert client_for(world["plain"]).get(perms).json()["fields"] == {}


@pytest.mark.django_db
def test_restriction_made_mid_request_applies_at_once(rf):
    """The 'no restrictions anywhere' shortcut must not hide a restriction created later in the same request."""
    from crum import set_current_request
    from plane.db.models import Issue, Project, State, User, Workspace
    from plane.roles.models import ItemRestriction

    owner = User.objects.create(email="o-gac@example.test", username="o-gac")
    viewer = User.objects.create(email="v-gac@example.test", username="v-gac")
    ws = Workspace.objects.create(name="G", slug="g-gac", owner=owner)
    project = Project.objects.create(name="P", identifier="PG", workspace=ws)
    state = State.objects.create(name="Todo", project=project, workspace=ws, group="unstarted")
    issue = Issue.objects.create(name="secret", project=project, workspace=ws, state=state, created_by=owner)
    request = rf.get("/")
    request.user = viewer
    set_current_request(request)
    try:
        assert Issue.objects.filter(pk=issue.pk).exists()  # nothing restricted yet: shortcut taken
        ItemRestriction.objects.create(issue=issue, project=project, workspace=ws, allowed_users=[owner.id])
        assert not Issue.objects.filter(pk=issue.pk).exists()
    finally:
        set_current_request(None)
