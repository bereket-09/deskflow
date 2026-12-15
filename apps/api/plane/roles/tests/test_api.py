# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.db.models import ProjectMember
from plane.roles.models import Role, RoleAssignment
from plane.roles.tests.conftest import client_for

pytestmark = pytest.mark.django_db


def url(w, suffix=""):
    return f"/api/roles/workspaces/{w['ws'].slug}/{suffix}"


def test_list_has_catalog_builtin_and_roles(world):
    r = client_for(world["plain"]).get(url(world))
    assert r.status_code == 200
    data = r.json()
    assert {"manage_sprints", "delete_items"} <= {p["key"] for p in data["permissions"]}
    assert [b["name"] for b in data["builtin"]] == ["Admin", "Member", "Guest"]
    assert data["roles"][0]["name"] == "Contractor" and data["roles"][0]["member_count"] == 1


def test_guest_cannot_list(world):
    assert client_for(world["guest"]).get(url(world)).status_code == 404


def test_only_workspace_admin_creates_edits_deletes(world):
    body = {"name": "Triager", "permissions": ["comment", "manage_sprints"], "base_role": 15}
    assert client_for(world["padmin"]).post(url(world), body, format="json").status_code == 403
    r = client_for(world["wsadmin"]).post(url(world), body, format="json")
    assert r.status_code == 201
    pk = r.json()["id"]
    assert client_for(world["padmin"]).patch(url(world, f"{pk}/"), {"name": "X"}, format="json").status_code == 404
    r = client_for(world["wsadmin"]).patch(url(world, f"{pk}/"), {"permissions": ["comment"]}, format="json")
    assert r.json()["permissions"] == ["comment"]
    assert client_for(world["wsadmin"]).delete(url(world, f"{pk}/")).status_code == 204


def test_validation(world):
    c = client_for(world["wsadmin"])
    assert c.post(url(world), {"name": ""}, format="json").status_code == 400
    assert c.post(url(world), {"name": "Admin"}, format="json").status_code == 400
    assert c.post(url(world), {"name": "Contractor"}, format="json").status_code == 400
    assert c.post(url(world), {"name": "A", "permissions": ["nope"]}, format="json").status_code == 400
    assert c.post(url(world), {"name": "A", "base_role": 20}, format="json").status_code == 400


def test_detail_lists_members(world):
    r = client_for(world["wsadmin"]).get(url(world, f"{world['role'].id}/"))
    assert r.json()["members"][0]["email"] == "holder@team.test"
    assert r.json()["members"][0]["project_identifier"] == "APP"


def test_delete_role_returns_holder_to_builtin(world):
    client_for(world["wsadmin"]).delete(url(world, f"{world['role'].id}/"))
    assert not RoleAssignment.objects.filter(member=world["holder"]).exists()
    assert client_for(world["holder"]).post(
        f"/api/agile/workspaces/team/projects/{world['project'].id}/sprints/", {"name": "S"}, format="json"
    ).status_code == 201


def test_assign_and_unassign(world):
    pid = world["project"].id
    c = client_for(world["padmin"])
    path = url(world, f"projects/{pid}/members/{world['plain'].id}/")
    assert c.put(path, {"role_id": str(world["role"].id)}, format="json").status_code == 200
    assert c.get(url(world, f"projects/{pid}/assignments/")).json()[str(world["plain"].id)]["name"] == "Contractor"
    assert c.put(path, {"role_id": None}, format="json").status_code == 200
    assert not RoleAssignment.objects.filter(member=world["plain"]).exists()


def test_assign_rules(world):
    pid = world["project"].id
    role = str(world["role"].id)
    # plain members can't assign
    assert client_for(world["plain"]).put(
        url(world, f"projects/{pid}/members/{world['plain'].id}/"), {"role_id": role}, format="json"
    ).status_code == 403
    # project admins can't be given a custom role (it would demote them)
    assert client_for(world["wsadmin"]).put(
        url(world, f"projects/{pid}/members/{world['padmin'].id}/"), {"role_id": role}, format="json"
    ).status_code == 400
    # a Guest at workspace level can't hold a Member-based role
    ProjectMember.objects.filter(member=world["guest"]).update(role=5)
    assert client_for(world["wsadmin"]).put(
        url(world, f"projects/{pid}/members/{world['guest'].id}/"), {"role_id": role}, format="json"
    ).status_code == 400


def test_assigning_sets_base_role(world):
    guest_role = Role.objects.create(workspace=world["ws"], name="Viewer", base_role=5, permissions=["comment"])
    pid = world["project"].id
    r = client_for(world["wsadmin"]).put(
        url(world, f"projects/{pid}/members/{world['plain'].id}/"), {"role_id": str(guest_role.id)}, format="json"
    )
    assert r.status_code == 200
    assert ProjectMember.objects.get(member=world["plain"]).role == 5


def test_my_permissions(world):
    pid = world["project"].id
    holder = client_for(world["holder"]).get(url(world, f"projects/{pid}/my-permissions/")).json()
    assert holder["role"]["name"] == "Contractor" and holder["permissions"] == []
    plain = client_for(world["plain"]).get(url(world, f"projects/{pid}/my-permissions/")).json()
    assert plain["role"] == {"id": None, "name": "Member", "builtin": True}
    assert "manage_sprints" in plain["permissions"] and "manage_versions" not in plain["permissions"]
    admin = client_for(world["padmin"]).get(url(world, f"projects/{pid}/my-permissions/")).json()
    assert "delete_items" in admin["permissions"]
