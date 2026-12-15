# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.db.models import IssueAssignee, IssueComment
from plane.workflows import services
from plane.workflows.models import Workflow
from plane.workitems.models import IssueExtra

from .conftest import client_for, issue_url, save_workflow, tr, wf_url


def patch_state(w, to, user="alice", issue=None):
    return client_for(w[user]).patch(issue_url(w, issue), {"state_id": str(w["states"][to].id)}, format="json")


def state_of(issue):
    issue.refresh_from_db()
    return issue.state_id


@pytest.mark.django_db
def test_disabled_workflow_allows_everything(world):
    save_workflow(world, [tr(world, "todo", "progress")], is_enabled=False)
    assert patch_state(world, "done").status_code == 204
    assert state_of(world["issue"]) == world["states"]["done"].id


@pytest.mark.django_db
def test_no_workflow_allows_everything(world):
    assert patch_state(world, "qa").status_code == 204


@pytest.mark.django_db
def test_allowed_and_denied_moves_through_real_patch(world):
    save_workflow(world, [tr(world, "todo", "progress", name="Start progress")])
    r = patch_state(world, "done")
    assert r.status_code == 400
    assert "not allowed" in r.data["state_id"]
    assert state_of(world["issue"]) == world["states"]["todo"].id
    assert patch_state(world, "progress").status_code == 204
    assert state_of(world["issue"]) == world["states"]["progress"].id
    # the reverse direction was never allowed
    assert patch_state(world, "todo").status_code == 400


@pytest.mark.django_db
def test_other_field_updates_are_not_blocked(world):
    save_workflow(world, [])
    r = client_for(world["alice"]).patch(issue_url(world), {"name": "Renamed"}, format="json")
    assert r.status_code == 204


@pytest.mark.django_db
def test_shortcuts_any_to_done_and_cancelled(world):
    save_workflow(world, [], allow_any_to_done=False, allow_from_any_to_cancelled=True)
    assert patch_state(world, "done").status_code == 400
    assert patch_state(world, "cancelled").status_code == 204
    save_workflow(world, [], allow_any_to_done=True, allow_from_any_to_cancelled=False)
    assert patch_state(world, "done").status_code == 204
    assert patch_state(world, "cancelled").status_code == 400


@pytest.mark.django_db
def test_any_state_transition(world):
    save_workflow(world, [tr(world, None, "blocked", name="Block")])
    assert patch_state(world, "blocked").status_code == 204


@pytest.mark.django_db
def test_role_condition(world):
    save_workflow(world, [tr(world, "todo", "progress", conditions={"roles": [20]})])
    r = patch_state(world, "progress", "alice")
    assert r.status_code == 400 and "project admins" in r.data["state_id"]
    assert patch_state(world, "progress", "admin").status_code == 204


@pytest.mark.django_db
def test_only_assignee_condition(world):
    save_workflow(world, [tr(world, "todo", "progress", conditions={"only_assignee": True})])
    r = patch_state(world, "progress")
    assert r.status_code == 400 and "assignee" in r.data["state_id"]
    IssueAssignee.objects.create(issue=world["issue"], assignee=world["alice"], project=world["project"], workspace=world["ws"])
    assert patch_state(world, "progress").status_code == 204


@pytest.mark.django_db
def test_require_assignee_validator(world):
    save_workflow(world, [tr(world, "todo", "progress", validators={"require_fields": ["assignee"]})])
    r = patch_state(world, "progress")
    assert r.status_code == 400
    assert r.data["state_id"] == "Assign the item before moving it to In Progress"
    IssueAssignee.objects.create(issue=world["issue"], assignee=world["admin"], project=world["project"], workspace=world["ws"])
    assert patch_state(world, "progress").status_code == 204


@pytest.mark.django_db
def test_require_estimate_validator(world):
    save_workflow(world, [tr(world, "todo", "progress", validators={"require_fields": ["estimate"]})])
    r = patch_state(world, "progress")
    assert r.status_code == 400 and "estimate" in r.data["state_id"]
    world["issue"].point = 3
    world["issue"].save()
    assert patch_state(world, "progress").status_code == 204


@pytest.mark.django_db
def test_require_comment_validator(world):
    save_workflow(world, [tr(world, "todo", "progress", validators={"require_fields": ["comment"]})])
    r = patch_state(world, "progress")
    assert r.status_code == 400 and "comment" in r.data["state_id"]
    IssueComment.objects.create(issue=world["issue"], comment_html="<p>ok</p>", project=world["project"], workspace=world["ws"], actor=world["alice"])
    assert patch_state(world, "progress").status_code == 204


@pytest.mark.django_db
def test_require_resolution_validator(world):
    save_workflow(world, [tr(world, "todo", "progress", validators={"require_fields": ["resolution"]})], set_resolution_on_done=False)
    r = patch_state(world, "progress")
    assert r.status_code == 400 and "resolution" in r.data["state_id"]
    IssueExtra.objects.create(issue=world["issue"], resolution="Fixed", project=world["project"], workspace=world["ws"])
    assert patch_state(world, "progress").status_code == 204


@pytest.mark.django_db
def test_checklist_validator_skips_when_app_missing_and_blocks_when_incomplete(world, monkeypatch):
    save_workflow(world, [tr(world, "todo", "progress", validators={"require_checklist_complete": True})])
    assert patch_state(world, "progress").status_code == 204  # plane.checklists has no incomplete_mandatory yet
    monkeypatch.setattr(services, "_incomplete_checklist", lambda issue: 2)
    world["issue"].state = world["states"]["todo"]
    world["issue"].save()
    r = patch_state(world, "progress")
    assert r.status_code == 400 and "checklist" in r.data["state_id"]


@pytest.mark.django_db
def test_post_function_assign_to_me_and_clear(world):
    save_workflow(
        world,
        [tr(world, "todo", "progress", post_functions={"assign_to_me": True}),
         tr(world, "progress", "todo", post_functions={"clear_assignee": True})],
    )
    assert patch_state(world, "progress").status_code == 204
    assert list(IssueAssignee.objects.filter(issue=world["issue"]).values_list("assignee_id", flat=True)) == [world["alice"].id]
    assert patch_state(world, "todo").status_code == 204
    assert not IssueAssignee.objects.filter(issue=world["issue"]).exists()


@pytest.mark.django_db
def test_assign_to_me_satisfies_require_assignee(world):
    save_workflow(world, [tr(world, "todo", "progress", validators={"require_fields": ["assignee"]}, post_functions={"assign_to_me": True})])
    assert patch_state(world, "progress").status_code == 204


@pytest.mark.django_db
def test_resolution_set_on_done(world):
    save_workflow(world, [tr(world, "todo", "done")])
    assert patch_state(world, "done").status_code == 204
    extra = IssueExtra.objects.get(issue=world["issue"])
    assert extra.resolution == "Done" and extra.resolved_at is not None


@pytest.mark.django_db
def test_existing_resolution_is_kept_on_done(world):
    save_workflow(world, [tr(world, "todo", "done")])
    IssueExtra.objects.create(issue=world["issue"], resolution="Won't fix", project=world["project"], workspace=world["ws"])
    assert patch_state(world, "done").status_code == 204
    assert IssueExtra.objects.get(issue=world["issue"]).resolution == "Won't fix"


@pytest.mark.django_db
def test_explicit_set_resolution_post_function(world):
    save_workflow(world, [tr(world, "todo", "cancelled", post_functions={"set_resolution": "Duplicate"})])
    assert patch_state(world, "cancelled").status_code == 204
    assert IssueExtra.objects.get(issue=world["issue"]).resolution == "Duplicate"


@pytest.mark.django_db
def test_allowed_targets_and_issue_transitions_endpoint(world):
    save_workflow(world, [tr(world, "todo", "progress", name="Start progress", validators={"require_fields": ["assignee"]}),
                          tr(world, "todo", "blocked", name="Block")])
    r = client_for(world["alice"]).get(wf_url(world, f"issues/{world['issue'].id}/transitions/"))
    assert r.status_code == 200
    by_id = {row["to_state_id"]: row for row in r.data}
    s = world["states"]
    assert str(s["todo"].id) not in by_id
    assert by_id[str(s["blocked"].id)] == {"to_state_id": str(s["blocked"].id), "name": "Block", "allowed": True, "reason": "", "needs_approval": False}
    progress = by_id[str(s["progress"].id)]
    assert progress["allowed"] is False and progress["reason"].startswith("Assign the item")
    assert by_id[str(s["done"].id)]["allowed"] is False


@pytest.mark.django_db
def test_transition_map_shape_and_roles(world):
    save_workflow(world, [tr(world, "todo", "progress"), tr(world, "progress", "review", conditions={"roles": [20]}),
                          tr(world, None, "blocked")], allow_from_any_to_cancelled=True)
    s = {k: str(v.id) for k, v in world["states"].items()}
    r = client_for(world["alice"]).get(wf_url(world, "transitions/"))
    assert r.status_code == 200 and r.data["enabled"] is True
    m = r.data["transitions"]
    assert set(m[s["todo"]]) == {s["progress"], s["blocked"], s["cancelled"]}
    assert set(m[s["progress"]]) == {s["blocked"], s["cancelled"]}  # review needs an admin
    admin = client_for(world["admin"]).get(wf_url(world, "transitions/")).data["transitions"]
    assert s["review"] in admin[s["progress"]]


@pytest.mark.django_db
def test_transition_map_when_disabled(world):
    r = client_for(world["alice"]).get(wf_url(world, "transitions/"))
    assert r.data == {"enabled": False, "transitions": {}}


@pytest.mark.django_db
def test_get_put_round_trip_and_replace(world):
    assert client_for(world["alice"]).get(wf_url(world)).data["transitions"] == []
    data = save_workflow(world, [tr(world, "todo", "progress", name="Go", conditions={"roles": [15, 20]},
                                     validators={"require_fields": ["assignee", "comment"]})])
    t = data["transitions"][0]
    assert t["name"] == "Go" and t["conditions"] == {"roles": [15, 20], "only_assignee": False}
    assert t["validators"]["require_fields"] == ["assignee", "comment"]
    data = save_workflow(world, [tr(world, "progress", "done")])
    assert len(data["transitions"]) == 1
    assert Workflow.objects.filter(project=world["project"]).count() == 1
    assert len(client_for(world["alice"]).get(wf_url(world)).data["transitions"]) == 1


@pytest.mark.django_db
def test_put_validation(world):
    s = world["states"]
    bad = [
        [{"from_state_id": None, "to_state_id": "00000000-0000-0000-0000-000000000000"}],
        [tr(world, "todo", "todo")],
        [tr(world, "todo", "done", conditions={"roles": [99]})],
        [tr(world, "todo", "done", validators={"require_fields": ["color"]})],
        [tr(world, "todo", "done", post_functions={"assign_to_me": True, "clear_assignee": True})],
    ]
    for transitions in bad:
        r = client_for(world["admin"]).put(wf_url(world), {"transitions": transitions}, format="json")
        assert r.status_code == 400, transitions
    assert s and not Workflow.objects.filter(project=world["project"]).exists()


@pytest.mark.django_db
def test_generate_default(world):
    r = client_for(world["admin"]).post(wf_url(world, "generate-default/"), {"enable": True}, format="json")
    assert r.status_code == 201
    s = {k: str(v.id) for k, v in world["states"].items()}
    pairs = {(t["from_state_id"], t["to_state_id"]) for t in r.data["transitions"]}
    assert r.data["is_enabled"] and r.data["allow_any_to_done"] is False
    for a, b in (("todo", "progress"), ("progress", "review"), ("review", "qa"), ("qa", "done")):
        assert (s[a], s[b]) in pairs
    assert (None, s["blocked"]) in pairs and (s["blocked"], s["progress"]) in pairs and (s["blocked"], s["todo"]) in pairs
    assert (s["todo"], s["done"]) not in pairs
    # the generated workflow is live: skipping the chain is refused, following it works
    assert client_for(world["alice"]).patch(issue_url(world), {"state_id": s["done"]}, format="json").status_code == 400
    r = client_for(world["alice"]).patch(issue_url(world), {"state_id": s["progress"]}, format="json")
    assert r.status_code == 400 and "Assign" in r.data["state_id"]


@pytest.mark.django_db
def test_permissions(world):
    # members can read, only admins can write
    assert client_for(world["alice"]).get(wf_url(world)).status_code == 200
    assert client_for(world["alice"]).put(wf_url(world), {"transitions": []}, format="json").status_code == 403
    assert client_for(world["alice"]).post(wf_url(world, "generate-default/")).status_code == 403
    # guests and non-members cannot even see it exists
    for who in ("guest", "outsider"):
        c = client_for(world[who])
        assert c.get(wf_url(world)).status_code == 404
        assert c.get(wf_url(world, "transitions/")).status_code == 404
        assert c.get(wf_url(world, f"issues/{world['issue'].id}/transitions/")).status_code == 404
        assert c.put(wf_url(world), {"transitions": []}, format="json").status_code == 404
    assert APIClientAnon().get(wf_url(world)).status_code in (401, 403)


def APIClientAnon():
    from rest_framework.test import APIClient

    return APIClient()
