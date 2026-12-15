# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Linking work items across projects of one workspace (relates to / blocks / duplicates)."""

import pytest

from plane.db.models import IssueRelation

from .conftest import client_for


def rel_url(w, ident, suffix="issue-relation/"):
    return f"/api/workspaces/ops/projects/{w.projects[ident].id}/issues/{w.issues[ident].id}/{suffix}"


def link(w, user, frm, to, relation_type="relates_to"):
    return client_for(user).post(
        rel_url(w, frm), {"relation_type": relation_type, "issues": [str(w.issues[to].id)]}, format="json"
    )


def related(w, user, ident):
    data = client_for(user).get(rel_url(w, ident)).data
    return {kind: sorted(i["name"] for i in items) for kind, items in data.items() if items}


@pytest.mark.django_db
@pytest.mark.parametrize("kind", ["relates_to", "duplicate", "blocked_by", "blocking"])
def test_member_links_items_across_projects(world, kind):
    assert link(world, world.member, "SUP", "PLAT", kind).status_code == 201
    assert IssueRelation.objects.count() == 1
    shown_here = related(world, world.member, "SUP")
    shown_there = related(world, world.member, "PLAT")
    opposite = {"relates_to": "relates_to", "duplicate": "duplicate", "blocked_by": "blocking", "blocking": "blocked_by"}
    assert shown_here == {kind: ["PLAT widget"]}
    assert shown_there == {opposite[kind]: ["SUP widget"]}


@pytest.mark.django_db
def test_cannot_link_to_an_item_in_a_project_you_are_not_in(world):
    # the staff member is not on TAL; the item id alone must not be enough
    r = link(world, world.member, "SUP", "TAL")
    assert r.status_code == 201  # the request itself is accepted ...
    assert IssueRelation.objects.count() == 0  # ... but nothing is linked to a board they cannot see


@pytest.mark.django_db
def test_relations_to_hidden_projects_are_not_listed(world):
    # an admin links SUP to TAL; the staff member (not on TAL) sees SUP but not the TAL item's details
    assert link(world, world.admin, "SUP", "TAL").status_code == 201
    assert related(world, world.member, "SUP") == {}
    assert related(world, world.admin, "SUP") == {"relates_to": ["TAL widget"]}


@pytest.mark.django_db
def test_picker_search_spans_projects_the_user_is_in(world):
    c = client_for(world.member)
    url = f"/api/workspaces/ops/projects/{world.projects['SUP'].id}/search-issues/"
    params = {"search": "widget", "workspace_search": "true", "issue_relation": "true", "issue_id": str(world.issues["SUP"].id)}
    found = {i["name"] for i in c.get(url, params).data}
    assert found == {"PLAT widget", "CTM widget"}  # not SUP itself (the item), not TAL (not a member)
    # without the workspace switch the picker stays inside the project
    params["workspace_search"] = "false"
    assert {i["name"] for i in c.get(url, params).data} == set()


@pytest.mark.django_db
def test_guest_search_only_sees_their_own_board(world):
    c = client_for(world.guest)
    url = f"/api/workspaces/ops/projects/{world.projects['CTM'].id}/search-issues/"
    found = c.get(url, {"search": "widget", "workspace_search": "true"}).data
    assert all(i["project__identifier"] == "CTM" for i in found)
    assert "SUP widget" not in {i["name"] for i in found}


@pytest.mark.django_db
def test_guest_cannot_link_items(world):
    r = client_for(world.guest).post(
        rel_url(world, "CTM"),
        {"relation_type": "relates_to", "issues": [str(world.issues["SUP"].id)]},
        format="json",
    )
    assert r.status_code in (403, 201)
    assert IssueRelation.objects.count() == 0
