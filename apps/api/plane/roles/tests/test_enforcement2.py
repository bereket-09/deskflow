# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Round 2: transition, comment, internal comments, project settings, bulk and cycle/module paths.

Each permission has a denied/allowed pair for the custom-role holder and a guard that the built-in
Admin/Member behave exactly as before."""

import pytest
from django.utils import timezone

from plane.db.models import Cycle, CycleIssue, Issue, IssueComment, Module, State
from plane.roles.tests.conftest import assign_issue, client_for, grant

pytestmark = pytest.mark.django_db


def proj(w):
    return f"/api/workspaces/{w['ws'].slug}/projects/{w['project'].id}"


def issue_url(w, pk=None):
    return f"{proj(w)}/issues/{(pk or w['issue'].id)}/"


def pj(w, app):
    return f"/api/{app}/workspaces/{w['ws'].slug}/projects/{w['project'].id}"


def second_state(w):
    return State.objects.create(name="Doing", group="started", project=w["project"], workspace=w["ws"])


def ids(response):
    data = response.json()
    rows = data.get("results", data) if isinstance(data, dict) else data
    return {r["id"] for r in rows}


# transition_items

def test_transition_denied_without_permission(world):
    grant(world, "edit_any_item")
    target = second_state(world)
    r = client_for(world["holder"]).patch(issue_url(world), {"state_id": str(target.id)}, format="json")
    assert r.status_code == 403
    world["issue"].refresh_from_db()
    assert world["issue"].state_id != target.id


def test_transition_allowed_with_permission_and_other_edits_still_work(world):
    grant(world, "edit_any_item")
    c = client_for(world["holder"])
    assert c.patch(issue_url(world), {"priority": "high"}, format="json").status_code == 204
    grant(world, "edit_any_item", "transition_items")
    target = second_state(world)
    assert c.patch(issue_url(world), {"state_id": str(target.id)}, format="json").status_code == 204
    world["issue"].refresh_from_db()
    assert world["issue"].state_id == target.id


def test_transition_builtin_member_and_admin_unchanged(world):
    target = second_state(world)
    assert client_for(world["plain"]).patch(issue_url(world), {"state_id": str(target.id)}, format="json").status_code == 204
    open_state = State.objects.get(name="Open", project=world["project"])
    assert client_for(world["padmin"]).patch(issue_url(world), {"state_id": str(open_state.id)}, format="json").status_code == 204


def test_workflow_endpoints_show_no_targets_without_transition(world):
    second_state(world)
    c = client_for(world["holder"])
    url = f"{pj(world, 'workflows')}/issues/{world['issue'].id}/transitions/"
    rows = c.get(url).json()
    assert rows and not any(r["allowed"] for r in rows)
    assert c.get(f"{pj(world, 'workflows')}/transitions/").json()["can_transition"] is False
    grant(world, "transition_items")
    assert all(r["allowed"] for r in c.get(url).json())
    # built-in members see their usual answer
    assert all(r["allowed"] for r in client_for(world["plain"]).get(url).json())


# comment

def test_comment_denied_without_permission(world):
    r = client_for(world["holder"]).post(f"{issue_url(world)}comments/", {"comment_html": "<p>hi</p>"}, format="json")
    assert r.status_code == 403
    assert IssueComment.objects.count() == 0


def test_comment_allowed_with_permission(world):
    grant(world, "comment")
    r = client_for(world["holder"]).post(f"{issue_url(world)}comments/", {"comment_html": "<p>hi</p>"}, format="json")
    assert r.status_code == 201


def test_comment_builtin_roles_unchanged(world):
    for who in ("plain", "padmin"):
        r = client_for(world[who]).post(f"{issue_url(world)}comments/", {"comment_html": "<p>hi</p>"}, format="json")
        assert r.status_code == 201, who


# see_internal_comments

def _comments(w):
    internal = IssueComment.objects.create(
        issue=w["issue"], project=w["project"], workspace=w["ws"], comment_html="<p>secret</p>", actor=w["padmin"], access="INTERNAL"
    )
    public = IssueComment.objects.create(
        issue=w["issue"], project=w["project"], workspace=w["ws"], comment_html="<p>open</p>", actor=w["padmin"], access="EXTERNAL"
    )
    return str(internal.id), str(public.id)


def test_internal_comments_hidden_without_permission(world):
    internal, public = _comments(world)
    got = ids(client_for(world["holder"]).get(f"{issue_url(world)}comments/"))
    assert public in got and internal not in got
    activity = client_for(world["holder"]).get(f"{issue_url(world)}history/")
    assert activity.status_code == 200
    assert "secret" not in activity.content.decode()


def test_internal_comments_visible_with_permission(world):
    internal, public = _comments(world)
    grant(world, "see_internal_comments")
    got = ids(client_for(world["holder"]).get(f"{issue_url(world)}comments/"))
    assert {internal, public} <= got
    assert "secret" in client_for(world["holder"]).get(f"{issue_url(world)}history/").content.decode()


def test_internal_comments_builtin_unchanged(world):
    internal, public = _comments(world)
    world["project"].guest_view_all_features = True
    world["project"].save()
    assert {internal, public} <= ids(client_for(world["plain"]).get(f"{issue_url(world)}comments/"))
    assert internal not in ids(client_for(world["guest"]).get(f"{issue_url(world)}comments/"))


def test_holder_without_internal_cannot_post_internal(world):
    grant(world, "comment")
    r = client_for(world["holder"]).post(
        f"{issue_url(world)}comments/", {"comment_html": "<p>x</p>", "access": "INTERNAL"}, format="json"
    )
    assert r.status_code == 201 and r.json()["access"] == "EXTERNAL"


# manage_project_settings

def test_settings_denied_without_permission(world):
    c = client_for(world["holder"])
    assert c.patch(proj(world) + "/", {"description": "x"}, format="json").status_code in (403,)
    assert c.post(f"{proj(world)}/states/", {"name": "Review", "color": "#111111", "group": "started"}, format="json").status_code == 403
    assert c.post(f"{proj(world)}/issue-labels/", {"name": "bug"}, format="json").status_code == 403
    assert c.put(f"{pj(world, 'workflows')}/", {"is_enabled": False, "transitions": []}, format="json").status_code == 403
    body = {"name": "R", "trigger": "item_created", "actions": [{"type": "set_field", "field": "priority", "value": "urgent"}]}
    assert c.post(f"{pj(world, 'automation')}/rules/", body, format="json").status_code == 403


def test_settings_allowed_with_permission(world):
    grant(world, "manage_project_settings")
    c = client_for(world["holder"])
    assert c.patch(proj(world) + "/", {"description": "x"}, format="json").status_code == 200
    r = c.post(f"{proj(world)}/states/", {"name": "Review", "color": "#111111", "group": "started"}, format="json")
    assert r.status_code == 200 or r.status_code == 201, r.content
    assert c.post(f"{proj(world)}/issue-labels/", {"name": "bug"}, format="json").status_code == 201
    assert c.put(f"{pj(world, 'workflows')}/", {"is_enabled": False, "transitions": []}, format="json").status_code == 200
    body = {"name": "R", "trigger": "item_created", "actions": [{"type": "set_field", "field": "priority", "value": "urgent"}]}
    assert c.post(f"{pj(world, 'automation')}/rules/", body, format="json").status_code == 201


def test_settings_builtin_roles_unchanged(world):
    member = client_for(world["plain"])
    assert member.post(f"{proj(world)}/states/", {"name": "Review", "color": "#111111", "group": "started"}, format="json").status_code == 403
    assert member.put(f"{pj(world, 'workflows')}/", {"transitions": []}, format="json").status_code == 403
    admin = client_for(world["padmin"])
    assert admin.patch(proj(world) + "/", {"description": "x"}, format="json").status_code == 200
    assert admin.post(f"{proj(world)}/issue-labels/", {"name": "bug"}, format="json").status_code == 201


# bulk delete

def test_bulk_delete_denied_without_permission(world):
    r = client_for(world["holder"]).delete(f"{proj(world)}/bulk-delete-issues/", {"issue_ids": [str(world["issue"].id)]}, format="json")
    assert r.status_code == 403
    assert Issue.objects.filter(pk=world["issue"].pk).exists()


def test_bulk_delete_allowed_with_delete_items(world):
    grant(world, "delete_items")
    r = client_for(world["holder"]).delete(f"{proj(world)}/bulk-delete-issues/", {"issue_ids": [str(world["issue"].id)]}, format="json")
    assert r.status_code == 200
    assert not Issue.objects.filter(pk=world["issue"].pk).exists()


def test_bulk_delete_builtin_unchanged(world):
    body = {"issue_ids": [str(world["issue"].id)]}
    assert client_for(world["plain"]).delete(f"{proj(world)}/bulk-delete-issues/", body, format="json").status_code == 403
    assert client_for(world["padmin"]).delete(f"{proj(world)}/bulk-delete-issues/", body, format="json").status_code == 200


# bulk dates / archive / cycle / module / backlog: edit_any_item

def _cycle(w):
    return Cycle.objects.create(name="C1", project=w["project"], workspace=w["ws"], owned_by=w["padmin"])


def _module(w):
    return Module.objects.create(name="M1", project=w["project"], workspace=w["ws"])


def test_cycle_add_denied_then_allowed(world):
    cycle = _cycle(world)
    url = f"{proj(world)}/cycles/{cycle.id}/cycle-issues/"
    c = client_for(world["holder"])
    assert c.post(url, {"issues": [str(world["issue"].id)]}, format="json").status_code == 403
    assert not CycleIssue.objects.filter(cycle=cycle).exists()
    assign_issue(world, world["holder"])  # their own item: allowed without edit_any_item
    assert c.post(url, {"issues": [str(world["issue"].id)]}, format="json").status_code == 201


def test_cycle_add_with_edit_any_and_builtin(world):
    cycle = _cycle(world)
    url = f"{proj(world)}/cycles/{cycle.id}/cycle-issues/"
    grant(world, "edit_any_item")
    assert client_for(world["holder"]).post(url, {"issues": [str(world["issue"].id)]}, format="json").status_code == 201
    other = Issue.objects.create(name="Other", project=world["project"], workspace=world["ws"], created_by=world["padmin"])
    assert client_for(world["plain"]).post(url, {"issues": [str(other.id)]}, format="json").status_code == 201


def test_cycle_remove_denied_without_edit(world):
    cycle = _cycle(world)
    CycleIssue.objects.create(cycle=cycle, issue=world["issue"], project=world["project"], workspace=world["ws"])
    url = f"{proj(world)}/cycles/{cycle.id}/cycle-issues/{world['issue'].id}/"
    assert client_for(world["holder"]).delete(url).status_code == 403
    assert CycleIssue.objects.filter(cycle=cycle).exists()


def test_module_add_denied_then_allowed(world):
    module = _module(world)
    url = f"{proj(world)}/modules/{module.id}/issues/"
    c = client_for(world["holder"])
    assert c.post(url, {"issues": [str(world["issue"].id)]}, format="json").status_code == 403
    grant(world, "edit_any_item")
    assert c.post(url, {"issues": [str(world["issue"].id)]}, format="json").status_code == 201
    assert client_for(world["plain"]).post(url, {"issues": [str(world["issue"].id)]}, format="json").status_code in (200, 201)


def test_bulk_dates_denied_then_allowed(world):
    body = {"updates": [{"id": str(world["issue"].id), "target_date": "2030-01-01"}]}
    c = client_for(world["holder"])
    assert c.post(f"{proj(world)}/issue-dates/", body, format="json").status_code == 403
    grant(world, "edit_any_item")
    assert c.post(f"{proj(world)}/issue-dates/", body, format="json").status_code == 200


def test_backlog_move_denied_then_allowed(world):
    url = f"{pj(world, 'agile')}/backlog/move/"
    sprint = client_for(world["padmin"]).post(f"{pj(world, 'agile')}/sprints/", {"name": "S1"}, format="json").json()["id"]
    body = {"issue_ids": [str(world["issue"].id)], "to": sprint}
    c = client_for(world["holder"])
    assert c.post(url, body, format="json").status_code == 403
    grant(world, "edit_any_item")
    assert c.post(url, body, format="json").status_code == 200
    assert client_for(world["plain"]).post(url, {**body, "to": "backlog"}, format="json").status_code == 200
