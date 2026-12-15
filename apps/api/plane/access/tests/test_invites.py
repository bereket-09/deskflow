# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Invite to board: one step creates the workspace invite (Guest or Member) and the board memberships on accept."""

import pytest

from plane.db.models import (
    ProjectMember,
    ProjectMemberInvite,
    WorkspaceMember,
    WorkspaceMemberInvite,
)

from .conftest import client_for, make_user

pytestmark = pytest.mark.django_db
URL = "/api/access/workspaces/ops/board-invites/"


def body(w, email="new@customer.test", kind="customer", boards=("CTM",)):
    return {"email": email, "kind": kind, "project_ids": [str(w["boards"][b].id) for b in boards]}


class TestInvite:
    def test_customer_invite_creates_guest_invite_and_pending_boards(self, world):
        r = client_for(world["admin"]).post(URL, body(world, boards=("CTM", "TAL")), format="json")
        assert r.status_code == 201, r.content
        result = r.json()["results"][0]
        assert result["status"] == "invited" and result["invite_link"].startswith("/workspace-invitations/")
        invite = WorkspaceMemberInvite.objects.get(email="new@customer.test")
        assert invite.role == 5
        assert set(
            ProjectMemberInvite.objects.filter(email="new@customer.test").values_list("project__identifier", flat=True)
        ) == {"CTM", "TAL"}

    def test_staff_invite_is_member(self, world):
        client_for(world["admin"]).post(URL, body(world, "dev@northwind.test", "staff", ("SUP",)), format="json")
        assert WorkspaceMemberInvite.objects.get(email="dev@northwind.test").role == 15
        assert ProjectMemberInvite.objects.get(email="dev@northwind.test").role == 15

    def test_pending_list_shows_boards(self, world):
        c = client_for(world["admin"])
        c.post(URL, body(world, boards=("CTM", "TAL")), format="json")
        rows = c.get(URL).json()["results"]
        assert rows[0]["email"] == "new@customer.test" and rows[0]["kind"] == "customer"
        assert {b["identifier"] for b in rows[0]["boards"]} == {"CTM", "TAL"}
        only_ctm = c.get(URL + f"?project_id={world['boards']['CTM'].id}").json()["results"]
        assert [b["identifier"] for b in only_ctm[0]["boards"]] == ["CTM"]

    def test_accepting_the_workspace_invite_adds_the_boards(self, world):
        client_for(world["admin"]).post(URL, body(world, boards=("CTM", "TAL")), format="json")
        invite = WorkspaceMemberInvite.objects.get(email="new@customer.test")
        newbie = make_user("new@customer.test")
        r = client_for(newbie).post(
            f"/api/workspaces/ops/invitations/{invite.id}/join/",
            {"token": invite.token, "accepted": True},
            format="json",
        )
        assert r.status_code == 200, r.content
        assert WorkspaceMember.objects.get(member=newbie, workspace=world["ws"]).role == 5
        rows = ProjectMember.objects.filter(member=newbie, is_active=True)
        assert {p.project.identifier for p in rows} == {"CTM", "TAL"} and {p.role for p in rows} == {5}
        assert not ProjectMemberInvite.objects.filter(email="new@customer.test").exists()
        # and the new customer sees only those boards
        listed = client_for(newbie).get("/api/workspaces/ops/projects/").json()
        assert sorted(p["identifier"] for p in listed) == ["CTM", "TAL"]

    def test_existing_workspace_member_is_added_straight_away(self, world):
        r = client_for(world["admin"]).post(URL, body(world, "tom@fabrikam.test", boards=("CTM",)), format="json")
        assert r.json()["results"][0]["status"] == "added"
        pm = ProjectMember.objects.get(member=world["tal"], project=world["boards"]["CTM"])
        assert pm.role == 5 and pm.is_active

    def test_board_admin_may_invite_to_own_board_only(self, world):
        lead = make_user("lead@northwind.test")
        WorkspaceMember.objects.create(workspace=world["ws"], member=lead, role=15)
        ProjectMember.objects.create(project=world["boards"]["CTM"], member=lead, role=20, workspace=world["ws"])
        c = client_for(lead)
        assert c.post(URL, body(world, boards=("CTM",)), format="json").status_code == 201
        assert c.post(URL, body(world, "x@y.test", boards=("CTM", "TAL")), format="json").status_code == 403

    def test_members_and_customers_cannot_invite(self, world):
        assert client_for(world["staff"]).post(URL, body(world), format="json").status_code == 403
        assert client_for(world["ctm"]).post(URL, body(world), format="json").status_code == 403

    def test_bad_input(self, world):
        c = client_for(world["admin"])
        assert (
            c.post(URL, {"email": "nope", "project_ids": [str(world["boards"]["CTM"].id)]}, format="json").status_code
            == 400
        )
        assert c.post(URL, {"email": "a@b.test", "project_ids": []}, format="json").status_code == 400

    def test_withdraw_removes_workspace_invite_when_no_board_left(self, world):
        c = client_for(world["admin"])
        c.post(URL, body(world), format="json")
        assert c.delete(URL + "?email=new@customer.test").status_code == 204
        assert not WorkspaceMemberInvite.objects.filter(email="new@customer.test").exists()
        assert c.get(URL).json()["results"] == []
