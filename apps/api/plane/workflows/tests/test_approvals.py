# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.db.models import IssueActivity, Notification, ProjectMember, WorkspaceMember
from plane.roles.models import Role, RoleAssignment
from plane.workflows.models import ApprovalRequest

from .conftest import client_for, issue_url, make_user, save_workflow, tr, wf_url


def approval_url(w, suffix="", issue=None):
    issue = issue or w["issue"]
    return wf_url(w, f"issues/{issue.id}/approval/{suffix}")


def patch_state(w, to, user="alice", issue=None, **extra):
    return client_for(w[user]).patch(issue_url(w, issue), {"state_id": str(w["states"][to].id), **extra}, format="json")


def state_of(issue):
    issue.refresh_from_db()
    return issue.state_id


def approval_rule(w, **cfg):
    cfg = {"required": True, "user_ids": [str(w["admin"].id)], **cfg}
    return tr(w, "todo", "done", approval=cfg)


def decide(w, user, approve, reason="", issue=None):
    return client_for(w[user]).post(approval_url(w, "decide/", issue), {"approve": approve, "reason": reason}, format="json")


def add_member(w, email, role=15):
    user = make_user(email)
    WorkspaceMember.objects.create(workspace=w["ws"], member=user, role=role)
    ProjectMember.objects.create(project=w["project"], member=user, role=role, workspace=w["ws"])
    return user


@pytest.mark.django_db
def test_blocked_transition_creates_a_pending_request_and_notifies_approvers(world):
    save_workflow(world, [approval_rule(world)])
    r = patch_state(world, "done")
    assert r.status_code == 202, r.data
    assert r.data["approval_required"] is True
    assert state_of(world["issue"]) == world["states"]["todo"].id  # not moved
    req = ApprovalRequest.objects.get(issue=world["issue"])
    assert req.status == "pending" and req.to_state_id == world["states"]["done"].id
    assert req.requested_by_id == world["alice"].id and req.required_count == 1
    note = Notification.objects.get(receiver=world["admin"], entity_identifier=world["issue"].id)
    assert "approval" in note.title and note.data["issue_activity"]["field"] == "workflow"
    assert IssueActivity.objects.filter(issue=world["issue"], field="approval").exists()
    # asking again does not pile up requests
    assert patch_state(world, "done").status_code == 202
    assert ApprovalRequest.objects.filter(issue=world["issue"]).count() == 1


@pytest.mark.django_db
def test_other_fields_in_the_same_update_are_still_saved(world):
    save_workflow(world, [approval_rule(world)])
    r = patch_state(world, "done", name="Renamed")
    assert r.status_code == 202
    world["issue"].refresh_from_db()
    assert world["issue"].name == "Renamed" and world["issue"].state_id == world["states"]["todo"].id


@pytest.mark.django_db
def test_approve_moves_the_item_and_records_who_approved(world):
    save_workflow(world, [approval_rule(world)])
    patch_state(world, "done")
    r = decide(world, "admin", True)
    assert r.status_code == 200, r.data
    assert r.data["status"] == "approved"
    assert state_of(world["issue"]) == world["states"]["done"].id
    approved = IssueActivity.objects.get(issue=world["issue"], field="approval", comment__startswith="approved")
    assert approved.actor_id == world["admin"].id
    assert ApprovalRequest.objects.get(issue=world["issue"]).status == "approved"
    # the requester hears about it
    assert Notification.objects.filter(receiver=world["alice"], title__startswith="approved").exists()


@pytest.mark.django_db
def test_reject_leaves_the_state_and_keeps_the_reason(world):
    save_workflow(world, [approval_rule(world)])
    patch_state(world, "done")
    assert decide(world, "admin", False).status_code == 400  # a reason is required
    r = decide(world, "admin", False, "Tests are red")
    assert r.status_code == 200 and r.data["status"] == "rejected"
    assert state_of(world["issue"]) == world["states"]["todo"].id
    req = ApprovalRequest.objects.get(issue=world["issue"])
    assert req.reason == "Tests are red"
    assert Notification.objects.filter(receiver=world["alice"], title__contains="Tests are red").exists()
    # and a new request can be made afterwards
    assert patch_state(world, "done").status_code == 202
    assert ApprovalRequest.objects.filter(issue=world["issue"], status="pending").count() == 1


@pytest.mark.django_db
def test_only_approvers_can_decide_and_guests_get_404(world):
    save_workflow(world, [approval_rule(world)])
    patch_state(world, "done")
    assert decide(world, "alice", True).status_code == 403  # the requester is not an approver
    assert decide(world, "guest", True).status_code == 404
    assert decide(world, "outsider", True).status_code == 404
    assert client_for(world["guest"]).get(approval_url(world)).status_code == 404
    assert state_of(world["issue"]) == world["states"]["todo"].id
    banner = client_for(world["alice"]).get(approval_url(world)).data
    assert banner["can_decide"] is False and banner["requested_by_name"]
    assert client_for(world["admin"]).get(approval_url(world)).data["can_decide"] is True


@pytest.mark.django_db
def test_two_approvals_needed(world):
    bob = add_member(world, "bob@team.test")
    world["bob"] = bob
    save_workflow(world, [approval_rule(world, user_ids=[str(world["admin"].id), str(bob.id)], count=2)])
    patch_state(world, "done")
    first = decide(world, "admin", True)
    assert first.status_code == 200 and first.data["status"] == "pending" and first.data["approved_count"] == 1
    assert state_of(world["issue"]) == world["states"]["todo"].id
    assert decide(world, "admin", True).status_code == 400  # no double vote
    assert decide(world, "bob", True).data["status"] == "approved"
    assert state_of(world["issue"]) == world["states"]["done"].id


@pytest.mark.django_db
def test_custom_role_and_project_admins_can_be_approvers(world):
    bob = add_member(world, "bob@team.test")
    world["bob"] = bob
    role = Role.objects.create(workspace=world["ws"], name="Release manager", base_role=15, permissions=[])
    RoleAssignment.objects.create(project=world["project"], workspace=world["ws"], role=role, member=bob)
    save_workflow(world, [approval_rule(world, user_ids=[], role_ids=[str(role.id)], admins=True)])
    patch_state(world, "done")
    req = ApprovalRequest.objects.get(issue=world["issue"])
    assert set(req.approver_ids) == {str(bob.id), str(world["admin"].id)}
    assert decide(world, "bob", True).data["status"] == "approved"


@pytest.mark.django_db
def test_listing_and_map_mark_the_move_as_needing_approval(world):
    save_workflow(world, [approval_rule(world), tr(world, "todo", "progress")])
    rows = client_for(world["alice"]).get(wf_url(world, f"issues/{world['issue'].id}/transitions/")).data
    by_name = {r["name"]: r for r in rows}
    assert by_name["Done"]["allowed"] and by_name["Done"]["needs_approval"] is True
    assert by_name["In Progress"]["needs_approval"] is False
    tmap = client_for(world["alice"]).get(wf_url(world, "transitions/")).data
    assert tmap["needs_approval"] == {str(world["states"]["todo"].id): [str(world["states"]["done"].id)]}


@pytest.mark.django_db
def test_moving_elsewhere_cancels_the_open_request(world):
    save_workflow(world, [approval_rule(world), tr(world, "todo", "progress")])
    patch_state(world, "done")
    assert patch_state(world, "progress").status_code == 204
    assert ApprovalRequest.objects.get(issue=world["issue"]).status == "cancelled"
    assert client_for(world["alice"]).get(approval_url(world)).data is None


@pytest.mark.django_db
def test_settings_validation(world):
    c = client_for(world["admin"])
    body = lambda cfg: {"is_enabled": True, "transitions": [tr(world, "todo", "done", approval=cfg)]}  # noqa: E731
    assert c.put(wf_url(world), body({"required": True}), format="json").status_code == 400  # no approver
    assert c.put(wf_url(world), body({"required": True, "admins": True, "count": 0}), format="json").status_code == 400
    assert c.put(wf_url(world), body({"required": True, "user_ids": [str(world["outsider"].id)]}), format="json").status_code == 400
    ok = c.put(wf_url(world), body({"required": True, "admins": True, "count": 2}), format="json")
    assert ok.status_code == 200 and ok.data["transitions"][0]["approval"]["count"] == 2


@pytest.mark.django_db
def test_automation_cannot_skip_approval(world):
    from plane.automation.actions import ActionError, run_transition

    save_workflow(world, [approval_rule(world)])
    with pytest.raises(ActionError):
        run_transition({"state_id": str(world["states"]["done"].id)}, world["issue"], world["alice"])
    assert state_of(world["issue"]) == world["states"]["todo"].id
