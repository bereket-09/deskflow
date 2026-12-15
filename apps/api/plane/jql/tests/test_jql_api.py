# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Integration tests for JQL compilation, permissions, saved filters, CSV export, and query count."""

from django.db import connection
from django.test.utils import CaptureQueriesContext
import pytest

from plane.db.models import Issue
from plane.jql.models import FilterFavourite, SavedFilter

from .conftest import client_for


def _keys(res):
    return [i["key"] for i in res.data["issues"]]


@pytest.mark.django_db
def test_compile_fields_and_functions(jql_world):
    w = jql_world
    alice = client_for(w["alice"])
    url = f"/api/jql/workspaces/{w['ws'].slug}/search/"

    # Empty query returns all visible non-secret issues (4 total: APP-1, APP-2, APP-3, API-1)
    r = alice.post(url, {"jql": ""}, format="json")
    assert r.status_code == 200
    assert r.data["total"] == 4
    assert set(_keys(r)) == {"APP-1", "APP-2", "APP-3", "API-1"}

    # Project & key
    r = alice.post(url, {"jql": "project = API"}, format="json")
    assert _keys(r) == ["API-1"]
    r = alice.post(url, {"jql": "key IN (APP-2, API-1) ORDER BY key ASC"}, format="json")
    assert _keys(r) == ["API-1", "APP-2"]

    # Text, summary, description
    r = alice.post(url, {"jql": 'text ~ "OAuth"'}, format="json")
    assert _keys(r) == ["APP-2"]
    r = alice.post(url, {"jql": 'summary ~ "search" AND description ~ "Navbar"'}, format="json")
    assert _keys(r) == ["APP-3"]
    r = alice.post(url, {"jql": 'project = APP AND text !~ "OAuth"'}, format="json")
    assert set(_keys(r)) == {"APP-1", "APP-3"}

    # Status & statusCategory
    r = alice.post(url, {"jql": 'status = "In Progress"'}, format="json")
    assert set(_keys(r)) == {"APP-1", "APP-2"}
    r = alice.post(url, {"jql": 'statusCategory = "Done"'}, format="json")
    assert _keys(r) == ["APP-3"]
    r = alice.post(url, {"jql": 'statusCategory = "To Do"'}, format="json")
    assert _keys(r) == ["API-1"]

    # Assignee (currentUser, display_name, email local part, membersOf)
    r = alice.post(url, {"jql": "assignee = currentUser()"}, format="json")
    assert _keys(r) == ["APP-2"]
    r = alice.post(url, {"jql": 'assignee = "Bob Jones"'}, format="json")
    assert _keys(r) == ["APP-3"]
    r = alice.post(url, {"jql": "assignee = bob"}, format="json")
    assert _keys(r) == ["APP-3"]
    r = alice.post(url, {"jql": "assignee IS EMPTY AND project = APP"}, format="json")
    assert _keys(r) == ["APP-1"]
    r = alice.post(url, {"jql": 'assignee IN membersOf("API")'}, format="json")
    assert _keys(r) == ["APP-2"]  # Alice is only member of API, assigned to APP-2

    # Reporter (IssueExtra vs created_by fallback) & Creator
    r = alice.post(url, {"jql": "reporter = bob"}, format="json")
    assert set(_keys(r)) == {"APP-2", "APP-3"}
    r = alice.post(url, {"jql": "creator = alice"}, format="json")
    assert set(_keys(r)) == {"APP-3", "API-1"}

    # Type, Priority (including Jira names & >=), Story Points
    r = alice.post(url, {"jql": "issuetype = Bug"}, format="json")
    assert _keys(r) == ["APP-2"]
    r = alice.post(url, {"jql": "priority = Highest"}, format="json")
    assert _keys(r) == ["APP-2"]
    r = alice.post(url, {"jql": "priority >= high ORDER BY priority DESC, key ASC"}, format="json")
    assert _keys(r) == ["APP-2", "APP-1"]
    r = alice.post(url, {"jql": '"Story Points" >= 5'}, format="json")
    assert _keys(r) == ["APP-2"]

    # Labels & Watchers
    r = alice.post(url, {"jql": "labels = auth"}, format="json")
    assert _keys(r) == ["APP-2"]
    r = alice.post(url, {"jql": "watcher = bob"}, format="json")
    assert _keys(r) == ["APP-2"]

    # Sprints (openSprints = planned + active, closedSprints, futureSprints, by name)
    r = alice.post(url, {"jql": "sprint IN openSprints() ORDER BY key ASC"}, format="json")
    assert _keys(r) == ["APP-1", "APP-2"]
    r = alice.post(url, {"jql": "sprint IN closedSprints()"}, format="json")
    assert _keys(r) == ["APP-3"]
    r = alice.post(url, {"jql": "sprint IN futureSprints()"}, format="json")
    assert _keys(r) == ["APP-1"]
    r = alice.post(url, {"jql": 'sprint = "Sprint 1"'}, format="json")
    assert _keys(r) == ["APP-2"]

    # Parent / Epic Link, FixVersion, AffectedVersion, Component, Resolution
    r = alice.post(url, {"jql": '"Epic Link" = APP-1'}, format="json")
    assert _keys(r) == ["APP-2"]
    r = alice.post(url, {"jql": "fixVersion = v2.0"}, format="json")
    assert _keys(r) == ["APP-2"]
    r = alice.post(url, {"jql": "affectedVersion = v1.0"}, format="json")
    assert _keys(r) == ["APP-2"]
    r = alice.post(url, {"jql": "component = Core"}, format="json")
    assert _keys(r) == ["APP-2"]
    r = alice.post(url, {"jql": "resolution = Unresolved"}, format="json")
    assert set(_keys(r)) == {"APP-1", "APP-2", "API-1"}
    r = alice.post(url, {"jql": "resolution IS NOT EMPTY"}, format="json")
    assert _keys(r) == ["APP-3"]

    # Dates & date functions
    r = alice.post(url, {"jql": "updated >= -7d"}, format="json")
    assert "APP-3" not in _keys(r)
    assert set(_keys(r)) == {"APP-1", "APP-2", "API-1"}
    r = alice.post(url, {"jql": "resolved >= startOfDay(-2) AND resolved <= endOfDay()"}, format="json")
    assert _keys(r) == ["APP-3"]
    r = alice.post(url, {"jql": "due IS NOT EMPTY AND due <= +5d"}, format="json")
    assert _keys(r) == ["APP-2"]


@pytest.mark.django_db
def test_permissions_and_guests(jql_world):
    w = jql_world
    url = f"/api/jql/workspaces/{w['ws'].slug}/search/"

    # Workspace guest and non-workspace member get 404
    assert client_for(w["ws_guest"]).post(url, {"jql": ""}, format="json").status_code == 404

    # Outsider (workspace member role=15, no project memberships) sees 0 items
    r_out = client_for(w["outsider"]).post(url, {"jql": ""}, format="json")
    assert r_out.status_code == 200 and r_out.data["total"] == 0

    # Guest in APP (role=5) sees 0 items even if querying project = APP
    r_guest = client_for(w["guest"]).post(url, {"jql": "project = APP"}, format="json")
    assert r_guest.status_code == 200 and r_guest.data["total"] == 0

    # Bob is member of APP only, NOT API or SEC
    r_bob = client_for(w["bob"]).post(url, {"jql": ""}, format="json")
    assert set(_keys(r_bob)) == {"APP-1", "APP-2", "APP-3"}
    r_bob_sec = client_for(w["bob"]).post(url, {"jql": "project = SEC"}, format="json")
    assert r_bob_sec.data["total"] == 0

    # Admin is member of all 3 projects
    r_admin = client_for(w["admin"]).post(url, {"jql": ""}, format="json")
    assert "SEC-1" in _keys(r_admin)


@pytest.mark.django_db
def test_errors_return_400_with_position(jql_world):
    w = jql_world
    url = f"/api/jql/workspaces/{w['ws'].slug}/search/"
    r = client_for(w["alice"]).post(url, {"jql": "statu = Done"}, format="json")
    assert r.status_code == 400
    assert "statu" in r.data["detail"] and r.data["position"] == 0

    r2 = client_for(w["alice"]).post(url, {"jql": "project = APP AND (status = Done"}, format="json")
    assert r2.status_code == 400
    assert r2.data["position"] == 32


@pytest.mark.django_db
def test_search_no_n_plus_one_queries(jql_world):
    w = jql_world
    url = f"/api/jql/workspaces/{w['ws'].slug}/search/"
    alice = client_for(w["alice"])

    # Warm query count with 4 items
    with CaptureQueriesContext(connection) as ctx1:
        r1 = alice.post(url, {"jql": ""}, format="json")
    assert r1.status_code == 200

    # Add 15 more issues to APP
    for i in range(15):
        Issue.objects.create(
            name=f"Bulk item {i}",
            project=w["proj_app"],
            workspace=w["ws"],
            state=w["s_todo"],
        )

    with CaptureQueriesContext(connection) as ctx2:
        r2 = alice.post(url, {"jql": "", "max_results": 50}, format="json")
    assert r2.status_code == 200 and r2.data["total"] == 19
    # Query count must stay constant regardless of issue count
    assert len(ctx2) == len(ctx1)
    # 11 = session, user, workspace, member, project ids, one custom-role restriction probe, count, items + 3 prefetches
    assert len(ctx2) <= 11


@pytest.mark.django_db
def test_autocomplete_and_fields(jql_world):
    w = jql_world
    alice = client_for(w["alice"])

    rf = alice.get(f"/api/jql/workspaces/{w['ws'].slug}/fields/")
    assert rf.status_code == 200
    field_names = {f["name"] for f in rf.data["fields"]}
    assert {"project", "key", "status", "statusCategory", "assignee", "sprint", "estimate"} <= field_names

    ra = alice.get(f"/api/jql/workspaces/{w['ws'].slug}/autocomplete/", {"field": "status", "q": "in"})
    assert ra.status_code == 200
    assert [item["value"] for item in ra.data["results"]] == ["In Progress"]


@pytest.mark.django_db
def test_saved_filters_crud_sharing_and_favourites(jql_world):
    w = jql_world
    alice = client_for(w["alice"])
    bob = client_for(w["bob"])
    outsider = client_for(w["outsider"])
    base = f"/api/jql/workspaces/{w['ws'].slug}/filters/"

    # Create private, project-shared (API), and workspace-shared filters
    r_priv = alice.post(base, {"name": "Mine", "jql": "assignee = currentUser()", "shared": "private"}, format="json")
    assert r_priv.status_code == 201
    r_api = alice.post(
        base,
        {"name": "API Bugs", "jql": "project = API", "shared": "project", "project_id": str(w["proj_api"].id)},
        format="json",
    )
    assert r_api.status_code == 201
    r_ws = alice.post(
        base,
        {"name": "All Urgent", "jql": "priority = urgent", "shared": "workspace", "is_favourite": True},
        format="json",
    )
    assert r_ws.status_code == 201 and r_ws.data["is_favourite"] is True

    # Bob sees workspace-shared only (not Alice's private, not API project filter since Bob isn't in API)
    bob_list = bob.get(base).data["results"]
    assert [f["name"] for f in bob_list] == ["All Urgent"]
    assert bob_list[0]["is_favourite"] is False  # Per-user favourite!

    # Bob stars All Urgent for himself
    fav_url = f"{base}{r_ws.data['id']}/favourite/"
    assert bob.post(fav_url, {}, format="json").data["is_favourite"] is True
    assert bob.get(base).data["results"][0]["is_favourite"] is True

    # Outsider sees workspace-shared, cannot edit Alice's filter (403)
    assert outsider.patch(f"{base}{r_ws.data['id']}/", {"name": "Hacked"}, format="json").status_code == 403
    assert bob.delete(f"{base}{r_ws.data['id']}/").status_code == 403

    # ?project= filter scopes by project
    api_list = alice.get(base, {"project": str(w["proj_api"].id)}).data["results"]
    assert [f["name"] for f in api_list] == ["API Bugs"]

    # Owner updates and deletes
    upd = alice.patch(
        f"{base}{r_priv.data['id']}/",
        {"name": "My Open", "jql": "resolution = Unresolved"},
        format="json",
    )
    assert upd.status_code == 200 and upd.data["name"] == "My Open"
    assert alice.delete(f"{base}{r_priv.data['id']}/").status_code == 204
    assert SavedFilter.objects.filter(pk=r_priv.data["id"]).count() == 0
    assert FilterFavourite.objects.filter(saved_filter_id=r_ws.data["id"]).count() == 2


@pytest.mark.django_db
def test_csv_export_neutralises_formulas(jql_world):
    w = jql_world
    Issue.objects.create(name="=HYPERLINK(1)", project=w["proj_app"], workspace=w["ws"], state=w["s_todo"])
    Issue.objects.create(name="@SUM(1+1)", project=w["proj_app"], workspace=w["ws"], state=w["s_todo"])

    r = client_for(w["alice"]).get(
        f"/api/jql/workspaces/{w['ws'].slug}/search/export/",
        {"jql": "project = APP ORDER BY key ASC"},
    )
    assert r.status_code == 200
    body = r.content.decode()
    assert "'=HYPERLINK(1)" in body
    assert "'@SUM(1+1)" in body
