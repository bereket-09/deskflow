# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.initiatives.tests.conftest import client_for, url

pytestmark = pytest.mark.django_db


def make_initiative(w, **extra):
    r = client_for(w["alice"]).post(url(w), {"name": "Q1 launch", **extra}, format="json")
    assert r.status_code == 201, r.data
    return r.data


def test_member_can_create_list_update_delete(world):
    w = world
    data = make_initiative(w, status="active", lead=str(w["alice"].id), start_date="2026-01-01", target_date="2026-03-31")
    assert data["status"] == "active" and data["lead_detail"]["id"] == str(w["alice"].id)
    c = client_for(w["alice"])
    assert [i["name"] for i in c.get(url(w)).data] == ["Q1 launch"]
    r = c.patch(url(w, f"{data['id']}/"), {"status": "done", "name": "Renamed"}, format="json")
    assert r.status_code == 200 and r.data["status"] == "done" and r.data["name"] == "Renamed"
    assert c.delete(url(w, f"{data['id']}/")).status_code == 204
    assert c.get(url(w)).data == []


def test_validation(world):
    w = world
    c = client_for(w["alice"])
    assert c.post(url(w), {"name": " "}, format="json").status_code == 400
    assert c.post(url(w), {"name": "x", "status": "weird"}, format="json").status_code == 400
    assert c.post(url(w), {"name": "x", "lead": str(w["outsider"].id)}, format="json").status_code == 400
    assert c.post(url(w), {"name": "x", "lead": str(w["guest"].id)}, format="json").status_code == 400


def test_guest_and_outsider_get_404(world):
    w = world
    data = make_initiative(w)
    for who in ("guest", "outsider"):
        c = client_for(w[who])
        assert c.get(url(w)).status_code == 404
        assert c.post(url(w), {"name": "x"}, format="json").status_code == 404
        assert c.get(url(w, f"{data['id']}/")).status_code == 404
        assert c.patch(url(w, f"{data['id']}/"), {"name": "x"}, format="json").status_code == 404
        assert c.delete(url(w, f"{data['id']}/")).status_code == 404


def test_only_creator_or_admin_deletes(world):
    w = world
    data = make_initiative(w)
    assert client_for(w["peer"]).delete(url(w, f"{data['id']}/")).status_code == 403
    assert client_for(w["admin"]).delete(url(w, f"{data['id']}/")).status_code == 204


def test_progress_rollup_epics_and_projects(world):
    w = world
    p, o, mk = w["project"], w["other"], w["issue"]
    epic = mk(p, w["st"]["todo"], "Big epic", type=w["epic_type"])
    mk(p, w["st"]["done"], "story done", parent=epic)
    mk(p, w["st"]["doing"], "story doing", parent=epic)
    story = mk(p, w["st"]["todo"], "story todo", parent=epic)
    mk(p, w["st"]["cancelled"], "sub cancelled", parent=story)
    # whole project 'other': 2 items (one done), plus an epic that must not count
    mk(o, w["st2"]["done"], "web done")
    mk(o, w["st2"]["todo"], "web todo")
    mk(o, w["st2"]["todo"], "web epic", type=w["epic_type"])

    data = make_initiative(w)
    c = client_for(w["alice"])
    base = url(w, f"{data['id']}/")
    assert c.post(base + "epics/", {"issue_id": str(epic.id)}, format="json").status_code == 201
    assert c.post(base + "projects/", {"project_id": str(o.id)}, format="json").status_code == 201

    detail = c.get(base).data
    # epic subtree: done, doing, todo, cancelled sub-task -> 4 items, 2 done (done + cancelled)
    assert detail["epics"][0]["progress"]["total"] == 4 and detail["epics"][0]["progress"]["done"] == 2
    assert detail["projects"][0]["progress"]["total"] == 2 and detail["projects"][0]["progress"]["done"] == 1
    overall = detail["progress"]
    assert overall["total"] == 6 and overall["done"] == 3 and overall["progress"] == 50
    assert overall["by_group"] == {"backlog": 0, "unstarted": 2, "started": 1, "completed": 2, "cancelled": 1}
    assert c.get(url(w)).data[0]["progress"]["total"] == 6


def test_overlap_counted_once_and_unlink(world):
    w = world
    p, mk = w["project"], w["issue"]
    epic = mk(p, w["st"]["todo"], "E", type=w["epic_type"])
    mk(p, w["st"]["done"], "child", parent=epic)
    data = make_initiative(w)
    c = client_for(w["alice"])
    base = url(w, f"{data['id']}/")
    c.post(base + "epics/", {"issue_id": str(epic.id)}, format="json")
    c.post(base + "projects/", {"project_id": str(p.id)}, format="json")
    assert c.get(base).data["progress"]["total"] == 1  # child reachable via epic and project
    assert c.delete(base + f"epics/{epic.id}/").status_code == 204
    assert c.delete(base + f"projects/{p.id}/").status_code == 204
    detail = c.get(base).data
    assert detail["epics"] == [] and detail["projects"] == [] and detail["progress"]["total"] == 0


def test_link_rejects_non_epic_and_foreign_ids(world):
    w = world
    task = w["issue"](w["project"], w["st"]["todo"], "plain task")
    base = url(w, f"{make_initiative(w)['id']}/")
    c = client_for(w["alice"])
    assert c.post(base + "epics/", {"issue_id": str(task.id)}, format="json").status_code == 400
    assert c.post(base + "projects/", {"project_id": "00000000-0000-0000-0000-000000000000"}, format="json").status_code == 400


def test_epic_options(world):
    w = world
    w["issue"](w["project"], w["st"]["todo"], "Alpha epic", type=w["epic_type"])
    w["issue"](w["project"], w["st"]["todo"], "plain task")
    c = client_for(w["alice"])
    assert [e["name"] for e in c.get(url(w, "epic-options/")).data] == ["Alpha epic"]
    assert c.get(url(w, "epic-options/?q=zzz")).data == []
    assert client_for(w["guest"]).get(url(w, "epic-options/")).status_code == 404
