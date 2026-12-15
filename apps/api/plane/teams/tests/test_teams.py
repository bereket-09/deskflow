# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.teams.models import ProjectTeam, ProjectTeamLink

from .conftest import client_for

URL = "/api/teams/workspaces/ops/teams/"


def ids(w, *idents):
    return [str(w.projects[i].id) for i in idents]


@pytest.mark.django_db
def test_admin_creates_and_regroups_teams(world):
    c = client_for(world.admin)
    r = c.post(URL, {"name": "Customers", "project_ids": ids(world, "CTM", "TAL")}, format="json")
    assert r.status_code == 201, r.content
    assert [p["identifier"] for p in r.data["projects"]] == ["CTM", "TAL"]
    assert r.data["jql"] == 'project in ("CTM", "TAL") ORDER BY updated DESC'
    internal = c.post(URL, {"name": "Internal", "project_ids": ids(world, "SUP", "PLAT", "TAL")}, format="json").data
    # TAL moved from Customers to Internal: a project is in one team only
    listing = c.get(URL).data
    by_name = {t["name"]: [p["identifier"] for p in t["projects"]] for t in listing["teams"]}
    assert by_name == {"Customers": ["CTM"], "Internal": ["SUP", "PLAT", "TAL"]}
    assert listing["ungrouped_projects"] == [] and listing["can_manage"] is True
    r = c.patch(f"{URL}{internal['id']}/", {"name": "Staff", "project_ids": ids(world, "SUP")}, format="json")
    assert r.status_code == 200 and r.data["name"] == "Staff" and len(r.data["projects"]) == 1
    listing = c.get(URL).data
    assert [p["identifier"] for p in listing["ungrouped_projects"]] == ["PLAT", "TAL"]
    assert c.delete(f"{URL}{internal['id']}/").status_code == 204
    assert ProjectTeamLink.objects.count() == 1


@pytest.mark.django_db
def test_only_admins_manage_teams_and_validation(world):
    team = ProjectTeam.objects.create(workspace=world.ws, name="Customers")
    for user in (world.member, world.guest):
        c = client_for(user)
        assert c.post(URL, {"name": "X"}, format="json").status_code == 403
        assert c.patch(f"{URL}{team.id}/", {"name": "Y"}, format="json").status_code == 403
        assert c.delete(f"{URL}{team.id}/").status_code == 403
    assert client_for(world.outsider).get(URL).status_code == 404  # not in the workspace
    c = client_for(world.admin)
    assert c.post(URL, {"name": " "}, format="json").status_code == 400
    assert c.post(URL, {"name": "customers"}, format="json").status_code == 400  # duplicate, case-insensitive
    assert c.post(URL, {"name": "Z", "project_ids": ["00000000-0000-0000-0000-000000000000"]}, format="json").status_code == 400


@pytest.mark.django_db
def test_people_only_see_teams_through_their_own_projects(world):
    admin = client_for(world.admin)
    admin.post(URL, {"name": "Customers", "project_ids": ids(world, "CTM", "TAL")}, format="json")
    admin.post(URL, {"name": "Internal", "project_ids": ids(world, "SUP", "PLAT")}, format="json")
    staff = client_for(world.member).get(URL).data
    assert {t["name"]: [p["identifier"] for p in t["projects"]] for t in staff["teams"]} == {
        "Customers": ["CTM"],
        "Internal": ["SUP", "PLAT"],
    }
    assert staff["can_manage"] is False
    guest = client_for(world.guest).get(URL).data
    assert [t["name"] for t in guest["teams"]] == ["Customers"]
    assert [p["identifier"] for p in guest["teams"][0]["projects"]] == ["CTM"]
    assert "TAL" not in guest["teams"][0]["jql"]
    internal_id = next(t["id"] for t in staff["teams"] if t["name"] == "Internal")
    assert client_for(world.guest).get(f"{URL}{internal_id}/").status_code == 404
    assert client_for(world.member).get(f"{URL}{internal_id}/").status_code == 200
