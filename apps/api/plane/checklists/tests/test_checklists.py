# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.checklists.models import Checklist, ChecklistItem, ChecklistTemplate
from plane.checklists.services import bulk_progress, incomplete_mandatory, progress
from plane.db.models import Issue, IssueActivity

from .conftest import (
    apply_template_url,
    checklist_detail_url,
    checklists_url,
    client_for,
    item_detail_url,
    items_url,
    progress_url,
    reorder_url,
    template_detail_url,
    templates_url,
)


@pytest.mark.django_db
def test_checklist_and_item_crud_with_activity(world):
    alice = client_for(world["alice"])

    # Create named checklist (defaults to "Checklist" when omitted)
    r = alice.post(checklists_url(world), {}, format="json")
    assert r.status_code == 201
    assert r.data["name"] == "Checklist"
    cid = r.data["id"]

    # Rename checklist
    r = alice.patch(checklist_detail_url(world, cid), {"name": "Definition of Done"}, format="json")
    assert r.status_code == 200
    assert r.data["name"] == "Definition of Done"

    # Add single item with mandatory, assignee, due_date, status
    r = alice.post(
        items_url(world, cid),
        {
            "text": "Run migrations",
            "is_mandatory": True,
            "assignee_id": str(world["bob"].id),
            "due_date": "2026-12-31",
            "status": "in_progress",
        },
        format="json",
    )
    assert r.status_code == 201
    assert len(r.data["items"]) == 1
    item = r.data["items"][0]
    item_id = item["id"]
    assert item["text"] == "Run migrations"
    assert item["is_mandatory"] is True
    assert item["assignee_id"] == str(world["bob"].id)
    assert item["due_date"] == "2026-12-31"
    assert item["status"] == "in_progress"
    assert item["is_checked"] is False
    assert r.data["progress"] == {"done": 0, "total": 1}
    assert r.data["incomplete_mandatory"] == 1

    # Edit text only -> no checklist activity yet
    r = alice.patch(item_detail_url(world, item_id), {"text": "Run DB migrations"}, format="json")
    assert r.status_code == 200
    assert r.data["item"]["text"] == "Run DB migrations"
    assert IssueActivity.objects.filter(issue=world["issue"], field="checklist", verb="updated").count() == 0

    # Check item -> records IssueActivity (field="checklist", verb="updated")
    r = alice.patch(item_detail_url(world, item_id), {"is_checked": True}, format="json")
    assert r.status_code == 200
    assert r.data["item"]["is_checked"] is True
    assert r.data["item"]["status"] == "done"
    assert r.data["item"]["checked_by"]["id"] == str(world["alice"].id)
    assert r.data["item"]["checked_at"] is not None
    assert r.data["progress"] == {"done": 1, "total": 1}
    assert r.data["incomplete_mandatory"] == 0

    activities = list(IssueActivity.objects.filter(issue=world["issue"], field="checklist", verb="updated"))
    assert len(activities) == 1
    assert activities[0].verb == "updated"
    assert activities[0].actor_id == world["alice"].id

    # Uncheck item -> records another IssueActivity
    r = alice.patch(item_detail_url(world, item_id), {"is_checked": False}, format="json")
    assert r.status_code == 200
    assert r.data["item"]["is_checked"] is False
    assert r.data["item"]["status"] == "open"
    assert r.data["item"]["checked_by"] is None
    assert r.data["incomplete_mandatory"] == 1
    assert IssueActivity.objects.filter(issue=world["issue"], field="checklist", verb="updated").count() == 2

    # GET checklists returns nested items and overall progress
    r = alice.get(checklists_url(world))
    assert r.status_code == 200
    assert len(r.data["results"]) == 1
    assert r.data["results"][0]["items"][0]["id"] == item_id
    assert r.data["progress"] == {"done": 0, "total": 1}
    assert r.data["incomplete_mandatory"] == 1

    # Delete item
    r = alice.delete(item_detail_url(world, item_id))
    assert r.status_code == 200
    assert r.data["progress"] == {"done": 0, "total": 0}
    assert ChecklistItem.objects.count() == 0

    # Delete checklist
    r = alice.delete(checklist_detail_url(world, cid))
    assert r.status_code == 200
    assert Checklist.objects.count() == 0


@pytest.mark.django_db
def test_paste_multiline_creates_one_item_per_line(world):
    alice = client_for(world["alice"])
    cid = alice.post(checklists_url(world), {"name": "QA"}, format="json").data["id"]

    r = alice.post(
        items_url(world, cid),
        {"text": "  Check logs  \n\nVerify metrics\r\n  Smoke test prod \n"},
        format="json",
    )
    assert r.status_code == 201
    texts = [i["text"] for i in r.data["items"]]
    assert texts == ["Check logs", "Verify metrics", "Smoke test prod"]
    assert r.data["progress"] == {"done": 0, "total": 3}

    # Rejects empty text or > 1000 chars
    assert alice.post(items_url(world, cid), {"text": "   \n  "}, format="json").status_code == 400
    assert alice.post(items_url(world, cid), {"text": "x" * 1001}, format="json").status_code == 400


@pytest.mark.django_db
def test_reorder_items(world):
    alice = client_for(world["alice"])
    cid = alice.post(checklists_url(world), {"name": "Steps"}, format="json").data["id"]
    created = alice.post(items_url(world, cid), {"text": "One\nTwo\nThree"}, format="json").data["items"]
    ids = [i["id"] for i in created]

    reordered = [ids[2], ids[0], ids[1]]
    r = alice.post(reorder_url(world), {"ids": reordered}, format="json")
    assert r.status_code == 200

    fetched = alice.get(checklists_url(world)).data["results"][0]["items"]
    assert [i["id"] for i in fetched] == reordered


@pytest.mark.django_db
def test_progress_and_mandatory_count_services(world):
    alice = client_for(world["alice"])
    c1 = alice.post(checklists_url(world), {"name": "List 1"}, format="json").data["id"]
    c2 = alice.post(checklists_url(world), {"name": "List 2"}, format="json").data["id"]

    i1 = alice.post(
        items_url(world, c1), {"text": "Mand 1", "is_mandatory": True}, format="json"
    ).data["items"][0]["id"]
    i2 = alice.post(
        items_url(world, c1), {"text": "Mand 2", "is_mandatory": True}, format="json"
    ).data["items"][0]["id"]
    alice.post(items_url(world, c2), {"text": "Opt 1", "is_mandatory": False}, format="json")

    assert progress(world["issue"]) == {"done": 0, "total": 3}
    assert incomplete_mandatory(world["issue"]) == 2

    alice.patch(item_detail_url(world, i1), {"is_checked": True}, format="json")
    assert progress(world["issue"]) == {"done": 1, "total": 3}
    assert incomplete_mandatory(world["issue"]) == 1

    # Deleting a checklist updates progress and mandatory counts immediately
    alice.delete(checklist_detail_url(world, c1))
    assert progress(world["issue"]) == {"done": 0, "total": 1}
    assert incomplete_mandatory(world["issue"]) == 0
    assert ChecklistItem.objects.filter(id=i2).count() == 0


@pytest.mark.django_db
def test_templates_and_apply_template(world):
    alice = client_for(world["alice"])
    admin = client_for(world["admin"])

    # Create a project template and a workspace-wide template
    r = alice.post(
        templates_url(world),
        {
            "name": "PR Review",
            "items": [
                {"text": "Tests pass", "is_mandatory": True},
                "Docs updated",
            ],
        },
        format="json",
    )
    assert r.status_code == 201
    proj_tpl_id = r.data["id"]
    assert r.data["is_workspace"] is False

    r = admin.post(
        templates_url(world),
        {
            "name": "Security Gate",
            "is_workspace": True,
            "items": [{"text": "Threat model reviewed", "is_mandatory": True}],
        },
        format="json",
    )
    assert r.status_code == 201
    ws_tpl_id = r.data["id"]
    assert r.data["is_workspace"] is True
    assert r.data["project"] is None

    # In the other project, admin sees the workspace-wide template but not APP's project template
    other_templates = admin.get(templates_url(world, project=world["other"])).data["results"]
    assert {t["id"] for t in other_templates} == {ws_tpl_id}

    # Apply project template to issue
    r = alice.post(apply_template_url(world), {"template_id": proj_tpl_id}, format="json")
    assert r.status_code == 201
    assert r.data["checklist"]["name"] == "PR Review"
    assert [i["text"] for i in r.data["checklist"]["items"]] == ["Tests pass", "Docs updated"]
    assert r.data["checklist"]["items"][0]["is_mandatory"] is True
    assert r.data["incomplete_mandatory"] == 1

    # Delete project template
    r = alice.delete(template_detail_url(world, proj_tpl_id))
    assert r.status_code == 200
    assert ChecklistTemplate.objects.filter(id=proj_tpl_id).count() == 0


@pytest.mark.django_db
@pytest.mark.parametrize("who", ["outsider", "guest"])
def test_non_members_and_guests_get_404(world, who):
    client = client_for(world[who])
    assert client.get(checklists_url(world)).status_code == 404
    assert client.post(checklists_url(world), {"name": "Nope"}, format="json").status_code == 404
    assert client.get(progress_url(world)).status_code == 404
    assert client.get(templates_url(world)).status_code == 404
    assert client.post(templates_url(world), {"name": "T", "items": ["x"]}, format="json").status_code == 404
    assert Checklist.objects.count() == 0


@pytest.mark.django_db
def test_cross_project_isolation(world):
    alice = client_for(world["alice"])
    admin = client_for(world["admin"])

    # Admin creates a checklist on the secret project's issue
    secret_cl = admin.post(
        checklists_url(world, issue=world["secret"], project=world["other"]),
        {"name": "Secret list"},
        format="json",
    ).data["id"]

    # Alice (member of APP only) cannot access secret issue or secret checklist via APP's URL
    assert alice.get(checklists_url(world, issue=world["secret"], project=world["project"])).status_code == 404
    assert alice.patch(checklist_detail_url(world, secret_cl), {"name": "Hacked"}, format="json").status_code == 404


@pytest.mark.django_db
def test_bulk_progress_query_count(world, django_assert_num_queries):
    issues = [
        Issue.objects.create(name=f"Task {i}", project=world["project"], workspace=world["ws"])
        for i in range(15)
    ]
    for idx, iss in enumerate(issues):
        cl = Checklist.objects.create(issue=iss, project=world["project"], workspace=world["ws"], name="CL")
        ChecklistItem.objects.create(
            checklist=cl, issue=iss, project=world["project"], workspace=world["ws"], text="A", is_checked=True
        )
        ChecklistItem.objects.create(
            checklist=cl,
            issue=iss,
            project=world["project"],
            workspace=world["ws"],
            text="B",
            is_checked=(idx % 2 == 0),
        )

    # Service bulk_progress executes strictly 1 SQL query regardless of number of issues
    with django_assert_num_queries(1):
        res = bulk_progress(issue_ids=[iss.id for iss in issues], project_id=world["project"].id)
    assert len(res) == 15
    assert res[str(issues[0].id)] == {"done": 2, "total": 2}
    assert res[str(issues[1].id)] == {"done": 1, "total": 2}

    # View bulk progress uses constant queries (session/user + membership + 1 bulk aggregate query)
    alice = client_for(world["alice"])
    ids_param = ",".join(str(iss.id) for iss in issues)
    with django_assert_num_queries(5):
        r = alice.get(f"{progress_url(world)}?issue_ids={ids_param}")
    assert r.status_code == 200
    assert len(r.data) == 15
    assert r.data[str(issues[0].id)] == {"done": 2, "total": 2}

    # Project-wide progress (without issue_ids, used by ChecklistBadge) also runs in constant queries
    with django_assert_num_queries(5):
        r_all = alice.get(progress_url(world))
    assert r_all.status_code == 200
    assert len(r_all.data) == 15
