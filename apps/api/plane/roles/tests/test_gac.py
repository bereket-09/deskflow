# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Granular access control: restricted work items and restricted fields.

The hidden item must never show up for people outside its allow-list in the list, detail, search, JQL,
sub-resource, notification-audience and export paths; admins, the creator and the allow-list always see it."""

import pytest

from plane.db.models import Issue
from plane.roles.models import ItemRestriction
from plane.roles.restrictions import acting_as, allowed_audience
from plane.roles.tests.conftest import client_for, grant, make_user

pytestmark = pytest.mark.django_db


def proj(w):
    return f"/api/workspaces/{w['ws'].slug}/projects/{w['project'].id}"


def restrict(w, issue=None, users=(), roles=()):
    return ItemRestriction.objects.create(
        issue=issue or w["issue"],
        project=w["project"],
        workspace=w["ws"],
        allowed_users=[u.id for u in users],
        allowed_roles=[r.id for r in roles],
    )


def listed(response):
    if response.status_code != 200:
        return set()
    data = response.json()
    rows = data.get("results", data) if isinstance(data, dict) else data
    return {r["id"] for r in rows}


def who_sees(w, fn):
    """Names of the world's people for whom fn(client) answers True."""
    return {name for name in ("wsadmin", "padmin", "plain", "holder", "guest") if fn(client_for(w[name]))}


# ---- list / detail / search / jql -----------------------------------------------------------------------------

def test_unrestricted_item_is_visible_to_everyone(world):
    sees = who_sees(world, lambda c: str(world["issue"].id) in listed(c.get(f"{proj(world)}/issues/")))
    assert {"padmin", "plain", "holder"} <= sees


def test_restricted_item_hidden_from_list_and_detail(world):
    restrict(world, users=[world["plain"]])
    iid = str(world["issue"].id)
    in_list = who_sees(world, lambda c: iid in listed(c.get(f"{proj(world)}/issues/")))
    assert in_list == {"padmin", "plain"}  # padmin is project admin and the creator
    on_detail = who_sees(world, lambda c: c.get(f"{proj(world)}/issues/{iid}/").status_code == 200)
    assert on_detail == {"padmin", "plain"}
    r = client_for(world["holder"]).get(f"{proj(world)}/issues/{iid}/")
    assert r.status_code == 404
    assert client_for(world["guest"]).get(f"{proj(world)}/issues/{iid}/").status_code in (403, 404)


def test_restricted_item_hidden_from_search_and_jql(world):
    restrict(world, users=[world["plain"]])
    search = f"{proj(world)}/search-issues/?search=login"
    jql = f"/api/jql/workspaces/{world['ws'].slug}/search/"
    iid = str(world["issue"].id)

    def in_search(c):
        r = c.get(search)
        body = r.json()
        rows = body.get("issues", body) if isinstance(body, dict) else body
        return r.status_code == 200 and iid in {i["id"] for i in rows if isinstance(i, dict)}

    def in_jql(c):
        r = c.post(jql, {"jql": ""}, format="json")
        return r.status_code == 200 and "APP-1" in {i["key"] for i in r.json()["issues"]}

    assert who_sees(world, in_search) == {"padmin", "plain"}
    assert who_sees(world, in_jql) == {"padmin", "plain"}


def test_allowed_custom_role_sees_item(world):
    restrict(world, roles=[world["role"]])
    iid = str(world["issue"].id)
    assert client_for(world["holder"]).get(f"{proj(world)}/issues/{iid}/").status_code == 200
    assert client_for(world["plain"]).get(f"{proj(world)}/issues/{iid}/").status_code == 404


def test_creator_always_sees_own_restricted_item(world):
    issue = Issue.objects.create(name="Mine", project=world["project"], workspace=world["ws"])
    Issue.objects.filter(pk=issue.pk).update(created_by=world["plain"])  # save() overwrites created_by without a request
    restrict(world, issue=issue)
    assert str(issue.id) in listed(client_for(world["plain"]).get(f"{proj(world)}/issues/"))
    assert str(issue.id) not in listed(client_for(world["holder"]).get(f"{proj(world)}/issues/"))


def test_sub_resources_of_restricted_item_are_404(world):
    restrict(world, users=[world["plain"]])
    iid = world["issue"].id
    holder = client_for(world["holder"])
    pid = world["project"].id
    urls = [f"{proj(world)}/issues/{iid}/{tail}" for tail in ("comments/", "history/", "issue-links/")]
    urls += [f"/api/time/workspaces/team/projects/{pid}/issues/{iid}/{tail}" for tail in ("time/", "worklogs/")]
    urls.append(f"/api/roles/workspaces/team/projects/{pid}/issues/{iid}/restriction/")
    for url in urls:
        assert holder.get(url).status_code == 404, url
    assert client_for(world["plain"]).get(f"{proj(world)}/issues/{iid}/comments/").status_code != 404


def test_edit_of_hidden_item_is_refused(world):
    grant(world, "edit_any_item")
    restrict(world, users=[world["plain"]])
    r = client_for(world["holder"]).patch(f"{proj(world)}/issues/{world['issue'].id}/", {"priority": "high"}, format="json")
    assert r.status_code == 404
    world["issue"].refresh_from_db()
    assert world["issue"].priority == "none"


def test_lifting_restriction_makes_item_visible_again(world):
    iid = str(world["issue"].id)
    url = f"/api/roles/workspaces/team/projects/{world['project'].id}/issues/{iid}/restriction/"
    admin = client_for(world["padmin"])
    r = admin.put(url, {"users": [str(world["plain"].id)], "roles": []}, format="json")
    assert r.status_code == 200 and r.json()["restricted"] is True
    assert client_for(world["holder"]).get(f"{proj(world)}/issues/{iid}/").status_code == 404
    assert admin.delete(url).json()["restricted"] is False
    assert client_for(world["holder"]).get(f"{proj(world)}/issues/{iid}/").status_code == 200


def test_only_admin_or_creator_can_restrict(world):
    url = f"/api/roles/workspaces/team/projects/{world['project'].id}/issues/{world['issue'].id}/restriction/"
    r = client_for(world["plain"]).put(url, {"users": []}, format="json")
    assert r.status_code == 403
    assert not ItemRestriction.objects.filter(issue=world["issue"]).exists()


def test_allow_list_only_takes_board_members(world):
    outsider = make_user("out@team.test")
    url = f"/api/roles/workspaces/team/projects/{world['project'].id}/issues/{world['issue'].id}/restriction/"
    r = client_for(world["padmin"]).put(url, {"users": [str(outsider.id)]}, format="json")
    assert r.status_code == 400


# ---- notifications and exports ---------------------------------------------------------------------------------

def test_notification_audience_drops_people_off_the_allow_list(world):
    everyone = {world[n].id for n in ("wsadmin", "padmin", "plain", "holder", "guest")}
    assert allowed_audience(world["issue"], everyone) == everyone
    restrict(world, users=[world["plain"]])
    assert allowed_audience(world["issue"], everyone) == {world["wsadmin"].id, world["padmin"].id, world["plain"].id}


def test_workspace_admin_sees_restricted_item_even_off_the_board(world):
    restrict(world, users=[world["plain"]])
    with acting_as(world["wsadmin"]):
        assert Issue.issue_objects.filter(pk=world["issue"].id).exists()


def test_acting_as_filters_background_jobs(world):
    restrict(world, users=[world["plain"]])
    assert Issue.issue_objects.filter(pk=world["issue"].id).exists()  # no request, no filter (system code)
    with acting_as(world["holder"]):
        assert not Issue.issue_objects.filter(pk=world["issue"].id).exists()
        assert not Issue.objects.filter(pk=world["issue"].id).exists()
    with acting_as(world["plain"]):
        assert Issue.issue_objects.filter(pk=world["issue"].id).exists()


def test_notification_list_hides_restricted_items(world):
    from plane.db.models import Notification

    Notification.objects.create(
        workspace=world["ws"], project=world["project"], receiver=world["holder"], entity_identifier=world["issue"].id,
        entity_name="issue", title="x", data={}, sender="in_app:issue_activities:subscribed",
    )
    url = f"/api/workspaces/{world['ws'].slug}/users/notifications/?type=all"
    holder = client_for(world["holder"])
    assert len(holder.get(url).json()["results"] if "results" in holder.get(url).json() else holder.get(url).json()) == 1
    restrict(world, users=[world["plain"]])
    body = holder.get(url).json()
    assert len(body["results"] if isinstance(body, dict) and "results" in body else body) == 0


# ---- restricted fields -------------------------------------------------------------------------------------------

def set_rules(world, **rules):
    world["role"].field_rules = rules
    world["role"].save()


def test_readonly_field_rejects_edit_with_clear_message(world):
    grant(world, "edit_any_item", "create_items")
    set_rules(world, priority="readonly")
    c = client_for(world["holder"])
    r = c.patch(f"{proj(world)}/issues/{world['issue'].id}/", {"priority": "high"}, format="json")
    assert r.status_code == 403
    assert "Priority" in str(r.json()) and "read-only" in str(r.json())
    world["issue"].refresh_from_db()
    assert world["issue"].priority == "none"
    # other fields are still editable, and so is priority for people on built-in roles
    assert c.patch(f"{proj(world)}/issues/{world['issue'].id}/", {"name": "New name"}, format="json").status_code == 204
    assert client_for(world["plain"]).patch(f"{proj(world)}/issues/{world['issue'].id}/", {"priority": "high"}, format="json").status_code == 204


def test_readonly_field_cannot_be_set_on_create_but_defaults_pass(world):
    grant(world, "edit_any_item", "create_items")
    set_rules(world, story_points="readonly", priority="readonly")
    c = client_for(world["holder"])
    assert c.post(f"{proj(world)}/issues/", {"name": "A", "priority": "urgent"}, format="json").status_code == 403
    assert c.post(f"{proj(world)}/issues/", {"name": "B"}, format="json").status_code == 201


def test_hidden_field_is_removed_from_list_and_detail(world):
    grant(world, "edit_any_item")
    set_rules(world, priority="hidden", story_points="hidden")
    world["issue"].priority = "high"
    world["issue"].save()
    holder, plain = client_for(world["holder"]), client_for(world["plain"])
    detail = holder.get(f"{proj(world)}/issues/{world['issue'].id}/").json()
    assert "priority" not in detail and "estimate_point" not in detail
    assert plain.get(f"{proj(world)}/issues/{world['issue'].id}/").json()["priority"] == "high"
    rows = holder.get(f"{proj(world)}/issues/").json()
    rows = rows.get("results", rows) if isinstance(rows, dict) else rows
    assert rows and all("priority" not in r for r in rows)


def test_time_tracking_field_rules(world):
    grant(world, "edit_any_item", "log_work_for_others")
    c = client_for(world["holder"])
    url = f"/api/time/workspaces/team/projects/{world['project'].id}/issues/{world['issue'].id}/worklogs/"
    assert c.get(url).status_code == 200
    set_rules(world, time_tracking="readonly")
    assert c.get(url).status_code == 200
    r = c.post(url, {"time_spent": "1h", "started_at": "2026-12-01T09:00:00Z"}, format="json")
    assert r.status_code == 403 and "Time tracking" in str(r.json())
    set_rules(world, time_tracking="hidden")
    assert c.get(url).status_code == 404


def test_my_permissions_lists_field_rules(world):
    set_rules(world, priority="hidden", dates="readonly")
    r = client_for(world["holder"]).get(f"/api/roles/workspaces/team/projects/{world['project'].id}/my-permissions/")
    assert r.json()["fields"] == {"priority": "hidden", "dates": "readonly"}
    assert client_for(world["plain"]).get(f"/api/roles/workspaces/team/projects/{world['project'].id}/my-permissions/").json()["fields"] == {}


def test_role_api_saves_field_rules(world):
    c = client_for(world["wsadmin"])
    r = c.patch(f"/api/roles/workspaces/team/{world['role'].id}/", {"field_rules": {"priority": "hidden"}}, format="json")
    assert r.status_code == 200 and r.json()["field_rules"] == {"priority": "hidden"}
    bad = c.patch(f"/api/roles/workspaces/team/{world['role'].id}/", {"field_rules": {"nope": "hidden"}}, format="json")
    assert bad.status_code == 400


def test_jql_cannot_filter_or_sort_on_a_hidden_field(world):
    # "priority = urgent" matching or not would reveal a priority the person may not see
    grant(world, "edit_any_item")
    set_rules(world, priority="hidden")
    world["issue"].priority = "urgent"
    world["issue"].save()
    jql = f"/api/jql/workspaces/{world['ws'].slug}/search/"

    def keys(c, q):
        r = c.post(jql, {"jql": q}, format="json")
        assert r.status_code == 200
        return {i["key"] for i in r.json()["issues"]}

    holder, plain = client_for(world["holder"]), client_for(world["plain"])
    assert "APP-1" in keys(plain, "priority = urgent")
    assert "APP-1" not in keys(holder, "priority = urgent")
    assert "APP-1" not in keys(holder, "priority != urgent")
    assert "APP-1" not in keys(holder, "ORDER BY priority DESC")
    # queries that don't use the hidden field still find it
    assert "APP-1" in keys(holder, "")
