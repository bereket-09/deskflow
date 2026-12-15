# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.agile.models import SprintState
from plane.db.models import CycleIssue, Issue
from plane.agile.tests.conftest import client_for, url


def ids(rows):
    return [r["id"] for r in rows]


@pytest.mark.django_db
class TestStatusAndBacklog:
    def test_derived_status_and_open_sprints_only(self, world):
        w = world
        w["issue"]("a", cycle=w["active"], point=3)
        w["issue"]("b", cycle=w["active"], state=w["done"], point=2)
        w["issue"]("c", cycle=w["future"])
        w["issue"]("d")
        w["issue"]("finished", state=w["done"])  # done and unsprinted: hidden from the backlog
        w["issue"]("old", cycle=w["old"])
        res = client_for(w["alice"]).get(url(w, "backlog/"))
        assert res.status_code == 200
        sprints = res.data["sprints"]
        assert [s["name"] for s in sprints] == ["Sprint 1", "Sprint 2"]
        assert [s["status"] for s in sprints] == ["active", "planned"]
        assert sprints[0]["issue_count"] == 2 and sprints[0]["done_count"] == 1
        assert sprints[0]["estimate_total"] == 5
        assert res.data["backlog_count"] == 2  # "d" and the open item left in a closed sprint
        assert res.data["completed_count"] == 1

    def test_stored_state_wins(self, world):
        w = world
        SprintState.objects.create(cycle=w["old"], project=w["project"], workspace=w["ws"], status="active")
        names = [s["name"] for s in client_for(w["alice"]).get(url(w, "backlog/")).data["sprints"]]
        assert names[0] == "Sprint 0"

    def test_time_estimate_total(self, world):
        from plane.timetracking.models import IssueEstimate

        w = world
        a = w["issue"]("a", cycle=w["active"])
        IssueEstimate.objects.create(issue=a, project=w["project"], workspace=w["ws"], original_minutes=90)
        sprint = client_for(w["alice"]).get(url(w, "backlog/")).data["sprints"][0]
        assert sprint["time_estimate_minutes"] == 90


@pytest.mark.django_db
class TestItems:
    def test_items_rows_and_order(self, world):
        w = world
        a = w["issue"]("a", cycle=w["active"], point=5)
        b = w["issue"]("b", cycle=w["active"])
        Issue.objects.filter(pk=a.pk).update(sort_order=20000)
        Issue.objects.filter(pk=b.pk).update(sort_order=10000)
        res = client_for(w["alice"]).get(url(w, f"backlog/items/?sprint={w['active'].id}"))
        assert [r["name"] for r in res.data["items"]] == ["b", "a"]
        row = res.data["items"][1]
        assert row["project_identifier"] == "APP" and row["estimate_point"] == "5"
        assert row["state"]["group"] == "unstarted" and row["assignee_ids"] == []

    def test_backlog_target(self, world):
        w = world
        w["issue"]("in sprint", cycle=w["active"])
        w["issue"]("free")
        res = client_for(w["alice"]).get(url(w, "backlog/items/?sprint=backlog"))
        assert [r["name"] for r in res.data["items"]] == ["free"]

    def test_query_count_is_flat(self, world, django_assert_max_num_queries):
        w = world
        for n in range(30):
            w["issue"](f"i{n}", cycle=w["active"])
        client = client_for(w["alice"])
        with django_assert_max_num_queries(14):
            res = client.get(url(w, f"backlog/items/?sprint={w['active'].id}"))
        assert len(res.data["items"]) == 30


@pytest.mark.django_db
class TestSprintLifecycle:
    def test_create_auto_name_and_patch(self, world):
        w = world
        client = client_for(w["alice"])
        res = client.post(url(w, "sprints/"), {}, format="json")
        assert res.status_code == 201 and res.data["name"] == "APP Sprint 1" or res.data["name"].startswith("APP Sprint")
        assert res.data["status"] == "planned"
        sid = res.data["id"]
        res = client.patch(url(w, f"sprints/{sid}/"), {"name": "Waiting on customer", "goal": "Chase"}, format="json")
        assert res.data["name"] == "Waiting on customer" and res.data["goal"] == "Chase"
        assert client.patch(url(w, f"sprints/{sid}/"), {"name": " "}, format="json").status_code == 400

    def test_start_requires_planned_and_end_date(self, world):
        w = world
        client = client_for(w["alice"])
        sid = client.post(url(w, "sprints/"), {}, format="json").data["id"]
        assert client.post(url(w, f"sprints/{sid}/start/"), {}, format="json").status_code == 400
        res = client.post(
            url(w, f"sprints/{sid}/start/"),
            {"start_date": "2026-12-01T00:00:00Z", "end_date": "2026-12-15T00:00:00Z", "goal": "Ship"},
            format="json",
        )
        assert res.status_code == 200 and res.data["status"] == "active" and res.data["goal"] == "Ship"
        assert client.post(url(w, f"sprints/{sid}/start/"), {}, format="json").status_code == 400
        assert client.post(url(w, f"sprints/{w['active'].id}/start/"), {}, format="json").status_code == 400

    @pytest.mark.parametrize("target", ["future", "new", "backlog"])
    def test_complete_carry_over(self, world, target):
        w = world
        done = w["issue"]("done", cycle=w["active"], state=w["done"])
        open_a = w["issue"]("open a", cycle=w["active"])
        open_b = w["issue"]("open b", cycle=w["active"])
        client = client_for(w["alice"])
        move_to = str(w["future"].id) if target == "future" else target
        res = client.post(url(w, f"sprints/{w['active'].id}/complete/"), {"move_open_to": move_to}, format="json")
        assert res.status_code == 200, res.data
        assert res.data["moved_count"] == 2 and res.data["sprint"]["status"] == "closed"
        assert CycleIssue.objects.filter(cycle=w["active"]).count() == 1  # only the done item stays
        assert CycleIssue.objects.filter(cycle=w["active"], issue=done).exists()
        if target == "backlog":
            assert not CycleIssue.objects.filter(issue__in=[open_a, open_b]).exists()
            assert res.data["target"] is None
        else:
            tid = res.data["target"]["id"]
            assert CycleIssue.objects.filter(cycle_id=tid, issue__in=[open_a, open_b]).count() == 2
            assert SprintState.objects.get(cycle=w["active"]).carried_over_to_id is not None
        names = [s["name"] for s in client.get(url(w, "backlog/")).data["sprints"]]
        assert "Sprint 1" not in names
        completed = client.get(url(w, "sprints/completed/")).data
        assert "Sprint 1" in [s["name"] for s in completed["results"]]

    def test_complete_rejects_foreign_target_and_non_active(self, world):
        w = world
        client = client_for(w["alice"])
        bad = client.post(url(w, f"sprints/{w['active'].id}/complete/"), {"move_open_to": str(w["old"].id)}, format="json")
        assert bad.status_code == 400
        assert client.post(url(w, f"sprints/{w['future'].id}/complete/"), {}, format="json").status_code == 400

    def test_delete_sprint_returns_items_to_backlog(self, world):
        w = world
        w["issue"]("a", cycle=w["future"])
        client = client_for(w["alice"])
        assert client.delete(url(w, f"sprints/{w['future'].id}/")).status_code == 204
        assert [s["name"] for s in client.get(url(w, "backlog/")).data["sprints"]] == ["Sprint 1"]
        assert client.get(url(w, "backlog/")).data["backlog_count"] == 1

    def test_completed_pagination(self, world):
        w = world
        client = client_for(w["alice"])
        res = client.get(url(w, "sprints/completed/?page_size=1"))
        assert res.data["count"] == 1 and res.data["has_next"] is False


@pytest.mark.django_db
class TestMoveAndRank:
    def test_move_between_sections_and_rank(self, world):
        w = world
        a = w["issue"]("a", cycle=w["active"])
        b = w["issue"]("b", cycle=w["active"])
        c = w["issue"]("c", cycle=w["active"])
        free = w["issue"]("free")
        client = client_for(w["alice"])
        # into the sprint, between a and b
        res = client.post(
            url(w, "backlog/move/"),
            {"issue_ids": [str(free.id)], "to": str(w["active"].id), "after_id": str(a.id)},
            format="json",
        )
        assert res.status_code == 200
        items = client.get(url(w, f"backlog/items/?sprint={w['active'].id}")).data["items"]
        assert [r["name"] for r in items] == ["a", "free", "b", "c"]
        # reorder within the sprint: c to the top
        client.post(
            url(w, "backlog/move/"),
            {"issue_ids": [str(c.id)], "to": str(w["active"].id), "before_id": str(a.id)},
            format="json",
        )
        items = client.get(url(w, f"backlog/items/?sprint={w['active'].id}")).data["items"]
        assert [r["name"] for r in items] == ["c", "a", "free", "b"]
        assert CycleIssue.objects.filter(issue=c).count() == 1
        # sprint to sprint
        client.post(url(w, "backlog/move/"), {"issue_ids": [str(b.id)], "to": str(w["future"].id)}, format="json")
        assert CycleIssue.objects.get(issue=b).cycle_id == w["future"].id
        # back to backlog
        client.post(url(w, "backlog/move/"), {"issue_ids": [str(a.id), str(b.id)], "to": "backlog"}, format="json")
        assert not CycleIssue.objects.filter(issue__in=[a, b]).exists()
        names = [r["name"] for r in client.get(url(w, "backlog/items/?sprint=backlog")).data["items"]]
        assert names == ["a", "b"]

    def test_rank_with_exhausted_gap_renumbers(self, world):
        w = world
        items = [w["issue"](f"i{n}", cycle=w["active"]) for n in range(3)]
        Issue.objects.filter(pk__in=[i.pk for i in items]).update(sort_order=65535)  # imported items tie
        extra = w["issue"]("x")
        client = client_for(w["alice"])
        client.post(
            url(w, "backlog/move/"),
            {"issue_ids": [str(extra.id)], "to": str(w["active"].id), "before_id": str(items[2].id)},
            format="json",
        )
        rows = client.get(url(w, f"backlog/items/?sprint={w['active'].id}")).data["items"]
        assert [r["name"] for r in rows] == ["i0", "i1", "x", "i2"]

    def test_move_multiple_keeps_order(self, world):
        w = world
        one, two = w["issue"]("one"), w["issue"]("two")
        client = client_for(w["alice"])
        client.post(
            url(w, "backlog/move/"), {"issue_ids": [str(two.id), str(one.id)], "to": str(w["future"].id)}, format="json"
        )
        rows = client.get(url(w, f"backlog/items/?sprint={w['future'].id}")).data["items"]
        assert [r["name"] for r in rows] == ["two", "one"]

    def test_move_validation(self, world):
        w = world
        client = client_for(w["alice"])
        a = w["issue"]("a")
        assert client.post(url(w, "backlog/move/"), {"issue_ids": [], "to": "backlog"}, format="json").status_code == 400
        res = client.post(url(w, "backlog/move/"), {"issue_ids": [str(a.id)], "to": str(w["old"].id)}, format="json")
        assert res.status_code == 400  # closed sprint


@pytest.mark.django_db
class TestPermissions:
    @pytest.mark.parametrize("who", ["guest", "outsider"])
    def test_guest_and_non_member_get_404(self, world, who):
        w = world
        client = client_for(w[who])
        sid = w["active"].id
        for path in ("backlog/", "backlog/items/", "sprints/completed/"):
            assert client.get(url(w, path)).status_code == 404
        for path in ("sprints/", "backlog/move/", f"sprints/{sid}/start/", f"sprints/{sid}/complete/"):
            assert client.post(url(w, path), {}, format="json").status_code == 404
        assert client.patch(url(w, f"sprints/{sid}/"), {"name": "x"}, format="json").status_code == 404
        assert client.delete(url(w, f"sprints/{sid}/")).status_code == 404

    def test_anonymous_rejected(self, world):
        from rest_framework.test import APIClient

        assert APIClient().get(url(world, "backlog/")).status_code in (401, 403)

    def test_other_project_cycle_is_404(self, world):
        w = world
        from plane.db.models import Cycle, Project, ProjectMember

        other = Project.objects.create(name="O", identifier="OTH", workspace=w["ws"])
        ProjectMember.objects.create(project=other, member=w["admin"], role=20, workspace=w["ws"])
        foreign = Cycle.objects.create(name="F", project=other, workspace=w["ws"], owned_by=w["admin"])
        res = client_for(w["alice"]).patch(url(w, f"sprints/{foreign.id}/"), {"name": "x"}, format="json")
        assert res.status_code == 404
