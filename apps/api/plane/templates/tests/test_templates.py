# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.checklists.models import Checklist, ChecklistItem
from plane.db.models import Issue, IssueAssignee, IssueLabel, Label, Project, State
from plane.templates.models import ProjectTemplate
from plane.workflows.models import Workflow, WorkflowTransition
from plane.workitems.models import CustomField, CustomFieldValue

from .conftest import client_for


def wi_url(w, suffix=""):
    return f"/api/templates/workspaces/{w['ws'].slug}/projects/{w['project'].id}/work-item-templates/{suffix}"


def body(w):
    return {
        "name": "Incident",
        "data": {
            "title": "Incident: ",
            "description_html": "<p>What happened?</p>",
            "priority": "high",
            "label_ids": [str(w["label"].id)],
            "assignee_ids": [str(w["member"].id)],
            "fields": {str(w["field"].id): 3},
            "checklists": [{"name": "Steps", "items": [{"text": "Page on-call", "is_mandatory": True}, {"text": "Write RCA"}]}],
            "subitems": [{"title": "Fix"}, {"title": "Postmortem", "priority": "low"}],
        },
    }


@pytest.mark.django_db
def test_template_crud_requires_admin_and_validates(world):
    member, admin = client_for(world["member"]), client_for(world["admin"])
    assert member.post(wi_url(world), body(world), format="json").status_code == 403
    r = admin.post(wi_url(world), body(world), format="json")
    assert r.status_code == 201
    assert r.data["data"]["fields"] == {str(world["field"].id): 3.0}
    bad = body(world)
    bad["data"]["fields"] = {str(world["field"].id): "abc"}
    assert admin.post(wi_url(world), bad, format="json").status_code == 400
    # members can list and read, strangers cannot
    assert len(member.get(wi_url(world)).data) == 1
    assert client_for(world["outsider"]).get(wi_url(world)).status_code == 404
    tid = r.data["id"]
    assert admin.patch(wi_url(world, f"{tid}/"), {"name": "Major incident"}, format="json").data["name"] == "Major incident"
    assert admin.delete(wi_url(world, f"{tid}/")).status_code == 204
    assert member.get(wi_url(world)).data == []


@pytest.mark.django_db
def test_create_item_from_template_sets_everything(world):
    tid = client_for(world["admin"]).post(wi_url(world), body(world), format="json").data["id"]
    r = client_for(world["member"]).post(wi_url(world, f"{tid}/create/"), {"name": "DB down"}, format="json")
    assert r.status_code == 201
    issue = Issue.objects.get(pk=r.data["id"])
    assert issue.name == "DB down" and issue.priority == "high" and issue.state_id == world["todo"].id
    assert IssueLabel.objects.filter(issue=issue, label=world["label"]).exists()
    assert IssueAssignee.objects.filter(issue=issue, assignee=world["member"]).exists()
    assert CustomFieldValue.objects.get(issue=issue, field=world["field"]).value == 3
    checklist = Checklist.objects.get(issue=issue)
    assert list(ChecklistItem.objects.filter(checklist=checklist).values_list("text", "is_mandatory")) == [
        ("Page on-call", True),
        ("Write RCA", False),
    ]
    assert set(Issue.objects.filter(parent=issue).values_list("name", flat=True)) == {"Fix", "Postmortem"}


@pytest.mark.django_db
def test_apply_template_to_existing_item_core_false_keeps_title(world):
    tid = client_for(world["admin"]).post(wi_url(world), body(world), format="json").data["id"]
    issue = Issue.objects.create(name="Mine", project=world["project"], workspace=world["ws"], priority="low")
    url = f"/api/templates/workspaces/{world['ws'].slug}/projects/{world['project'].id}/issues/{issue.id}/apply-template/"
    r = client_for(world["member"]).post(url, {"template_id": tid, "core": False}, format="json")
    assert r.status_code == 200
    issue.refresh_from_db()
    assert issue.name == "Mine" and issue.priority == "low"
    assert Issue.objects.filter(parent=issue).count() == 2


@pytest.mark.django_db
def test_project_template_roundtrip(world):
    w = world
    wf = Workflow.objects.create(project=w["project"], is_enabled=True)
    WorkflowTransition.objects.create(workflow=wf, project=w["project"], from_state=w["todo"], to_state=w["done"], name="Finish")
    admin = client_for(w["admin"])
    admin.post(wi_url(w), body(w), format="json")
    r = admin.post(
        f"/api/templates/workspaces/{w['ws'].slug}/projects/{w['project'].id}/save-as-template/",
        {"name": "Software"},
        format="json",
    )
    assert r.status_code == 201 and r.data["summary"]["states"] == 2
    assert client_for(w["member"]).post(
        f"/api/templates/workspaces/{w['ws'].slug}/projects/{w['project'].id}/save-as-template/", {"name": "x"}, format="json"
    ).status_code == 403
    tid = r.data["id"]
    create = f"/api/templates/workspaces/{w['ws'].slug}/project-templates/{tid}/create-project/"
    r = client_for(w["member"]).post(create, {"name": "Copy", "identifier": "cpy"}, format="json")
    assert r.status_code == 201
    new = Project.objects.get(pk=r.data["id"])
    assert new.identifier == "CPY"
    assert set(State.objects.filter(project=new).values_list("name", flat=True)) == {"Todo", "Done"}
    assert State.objects.get(project=new, name="Todo").default
    assert Label.objects.filter(project=new, name="infra").exists()
    assert CustomField.objects.filter(project=new, name="Customer impact").exists()
    t = WorkflowTransition.objects.get(workflow__project=new)
    assert (t.from_state.name, t.to_state.name, t.to_state.project_id) == ("Todo", "Done", new.id)
    assert new.project_projectmember.filter(member=w["member"], role=20).exists()
    # the work item template came along with ids remapped to the new project's label and field
    copied = new.project_workitemtemplate.get()
    assert copied.data["label_ids"] == [str(Label.objects.get(project=new, name="infra").id)]
    assert list(copied.data["fields"]) == [str(CustomField.objects.get(project=new).id)]
    # duplicates are refused
    assert client_for(w["member"]).post(create, {"name": "Copy2", "identifier": "CPY"}, format="json").status_code == 400
    assert ProjectTemplate.objects.count() == 1
