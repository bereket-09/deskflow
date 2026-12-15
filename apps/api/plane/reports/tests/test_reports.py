# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from datetime import timedelta

import pytest
from rest_framework.test import APIClient

from plane.agile.models import SprintState
from plane.agile.services import complete_sprint
from plane.db.models import Cycle, CycleIssue, Issue, IssueType
from plane.reports.tests.conftest import add_cycle_activity, add_state_activity, client_for, set_created_at, url
from plane.timetracking.models import IssueEstimate, WorkLog


@pytest.mark.django_db
class TestPermissionsAndValidation:
    def test_access_requires_project_member_or_returns_404(self, world):
        w = world
        cycle = Cycle.objects.create(
            name="S1",
            project=w["project"],
            workspace=w["ws"],
            owned_by=w["admin"],
            start_date=w["now"] - timedelta(days=4),
            end_date=w["now"] + timedelta(days=3),
        )
        endpoints = [
            "sprints/",
            f"burndown/?sprint={cycle.id}",
            "velocity/",
            f"sprint-report/?sprint={cycle.id}",
            "created-vs-resolved/",
            "cumulative-flow/",
        ]
        anon = APIClient()
        for ep in endpoints:
            assert anon.get(url(w, ep)).status_code in (401, 403)
            assert client_for(w["guest"]).get(url(w, ep)).status_code == 404
            assert client_for(w["outsider"]).get(url(w, ep)).status_code == 404
            assert client_for(w["alice"]).get(url(w, ep)).status_code == 200
            assert client_for(w["admin"]).get(url(w, ep)).status_code == 200

    def test_validation_and_cross_project_isolation(self, world):
        w = world
        client = client_for(w["admin"])
        assert client.get(url(w, "burndown/")).status_code == 400
        assert client.get(url(w, "burndown/?sprint=bad-id")).status_code == 400
        assert client.get(url(w, f"burndown/?sprint={w['other_cycle'].id}")).status_code == 404

        cycle = Cycle.objects.create(name="S1", project=w["project"], workspace=w["ws"], owned_by=w["admin"])
        assert client.get(url(w, f"burndown/?sprint={cycle.id}&metric=invalid")).status_code == 400
        assert client.get(url(w, "velocity/?limit=abc")).status_code == 400
        assert client.get(url(w, "created-vs-resolved/?days=abc")).status_code == 400
        assert client.get(url(w, "cumulative-flow/?days=abc")).status_code == 400

        res = client.get(url(w, f"burndown/?sprint={cycle.id}"))
        assert res.status_code == 200
        assert res.data["has_dates"] is False
        assert res.data["series"] == []


@pytest.mark.django_db
class TestBurndownReport:
    def test_points_burndown_with_scope_changes_and_completion(self, world):
        w = world
        now = w["now"]
        start = now - timedelta(days=4)
        end = now
        cycle = Cycle.objects.create(
            name="Sprint 1",
            project=w["project"],
            workspace=w["ws"],
            owned_by=w["admin"],
            start_date=start.replace(hour=0),
            end_date=end.replace(hour=23, minute=59),
        )
        SprintState.objects.create(
            cycle=cycle,
            project=w["project"],
            workspace=w["ws"],
            status="active",
            started_at=start.replace(hour=9),
        )

        # i1 (5 pts): in at start, completed on day 1 (start + 1 day)
        i1 = w["issue"]("Initial done", state=w["done"], point=5, created_at=start - timedelta(days=1))
        Issue.all_objects.filter(pk=i1.pk).update(completed_at=start + timedelta(days=1, hours=3))
        w["attach"](i1, cycle, when=start.replace(hour=8))
        add_cycle_activity(w["project"], w["ws"], i1, cycle, when=start.replace(hour=8), verb="created")
        add_state_activity(w["project"], w["ws"], i1, w["todo"], w["done"], when=start + timedelta(days=1, hours=3))

        # i2 (3 pts): in at start, still open
        i2 = w["issue"]("Still open", state=w["doing"], point=3, created_at=start - timedelta(days=1))
        w["attach"](i2, cycle, when=start.replace(hour=8))
        add_cycle_activity(w["project"], w["ws"], i2, cycle, when=start.replace(hour=8), verb="created")

        # i3 (8 pts): in at start, removed on day 2
        i3 = w["issue"]("Removed scope", state=w["todo"], point=8, created_at=start - timedelta(days=1))
        ci3 = w["attach"](i3, cycle, when=start.replace(hour=8))
        set_created_at(CycleIssue, ci3, start.replace(hour=8))
        CycleIssue.all_objects.filter(pk=ci3.pk).update(deleted_at=start + timedelta(days=2, hours=2))
        add_cycle_activity(w["project"], w["ws"], i3, cycle, when=start.replace(hour=8), verb="created")
        add_cycle_activity(w["project"], w["ws"], i3, cycle, when=start + timedelta(days=2, hours=2), verb="deleted")

        # i4 (2 pts): added mid-sprint on day 2, completed on day 3
        i4 = w["issue"]("Added mid", state=w["done"], point=2, created_at=start + timedelta(days=2))
        Issue.all_objects.filter(pk=i4.pk).update(completed_at=start + timedelta(days=3, hours=1))
        w["attach"](i4, cycle, when=start + timedelta(days=2, hours=1))
        add_cycle_activity(w["project"], w["ws"], i4, cycle, when=start + timedelta(days=2, hours=1), verb="created")
        add_state_activity(w["project"], w["ws"], i4, w["todo"], w["done"], when=start + timedelta(days=3, hours=1))

        res = client_for(w["alice"]).get(url(w, f"burndown/?sprint={cycle.id}&metric=points"))
        assert res.status_code == 200
        data = res.data
        assert data["initial_value"] == 16.0  # 5 + 3 + 8
        assert len(data["series"]) == 5
        # Day 0: 16 remaining, ideal 16
        assert data["series"][0]["ideal"] == 16.0
        assert data["series"][0]["remaining"] == 16.0
        # Day 1: i1 completed -> 11 remaining, ideal 12
        assert data["series"][1]["ideal"] == 12.0
        assert data["series"][1]["remaining"] == 11.0
        assert data["series"][1]["completed_today"] == 5.0
        # Day 2: i3 removed (-8), i4 added (+2) -> 5 remaining (i2 + i4)
        assert data["series"][2]["remaining"] == 5.0
        assert data["series"][2]["added_today"] == 2.0
        assert data["series"][2]["removed_today"] == 8.0
        # Day 3: i4 completed (-2) -> 3 remaining (i2)
        assert data["series"][3]["remaining"] == 3.0
        # Day 4: 3 remaining, ideal 0
        assert data["series"][4]["ideal"] == 0.0
        assert data["series"][4]["remaining"] == 3.0

        assert len(data["scope_changes"]) == 2
        assert [(s["type"], s["issue_key"], s["value"]) for s in data["scope_changes"]] == [
            ("added", f"APP-{i4.sequence_id}", 2.0),
            ("removed", f"APP-{i3.sequence_id}", 8.0),
        ]

        # Count metric check
        cnt_res = client_for(w["alice"]).get(url(w, f"burndown/?sprint={cycle.id}&metric=count"))
        assert cnt_res.status_code == 200
        assert cnt_res.data["initial_value"] == 3.0
        assert cnt_res.data["series"][-1]["remaining"] == 1.0

    def test_time_burndown_uses_estimates_and_worklogs(self, world):
        w = world
        now = w["now"]
        start = now - timedelta(days=2)
        cycle = Cycle.objects.create(
            name="Time Sprint",
            project=w["project"],
            workspace=w["ws"],
            owned_by=w["admin"],
            start_date=start.replace(hour=0),
            end_date=(now + timedelta(days=2)).replace(hour=23),
        )
        i1 = w["issue"]("Task 1", state=w["doing"], created_at=start - timedelta(days=1))
        w["attach"](i1, cycle)
        IssueEstimate.objects.create(issue=i1, project=w["project"], workspace=w["ws"], original_minutes=240)
        WorkLog.objects.create(
            issue=i1,
            project=w["project"],
            workspace=w["ws"],
            user=w["alice"],
            minutes=60,
            started_at=start + timedelta(days=1, hours=2),
        )

        res = client_for(w["alice"]).get(url(w, f"burndown/?sprint={cycle.id}&metric=time"))
        assert res.status_code == 200
        assert res.data["unit"] == "minutes"
        assert res.data["initial_value"] == 240.0
        # Day 0: 240, Day 1: 180 (60m logged), Day 2 (today): 180, Day 3 & 4 (future): None
        assert res.data["series"][0]["remaining"] == 240.0
        assert res.data["series"][1]["remaining"] == 180.0
        assert res.data["series"][2]["remaining"] == 180.0
        assert res.data["series"][3]["remaining"] is None
        assert res.data["series"][4]["remaining"] is None

    def test_burndown_query_count_is_flat(self, world, django_assert_max_num_queries):
        w = world
        now = w["now"]
        cycle = Cycle.objects.create(
            name="Scale Sprint",
            project=w["project"],
            workspace=w["ws"],
            owned_by=w["admin"],
            start_date=now - timedelta(days=7),
            end_date=now,
        )
        for n in range(25):
            obj = w["issue"](f"Item {n}", state=w["done"] if n % 2 == 0 else w["todo"], point=2)
            w["attach"](obj, cycle)
            add_cycle_activity(w["project"], w["ws"], obj, cycle, when=now - timedelta(days=7))
        client = client_for(w["alice"])
        client.get(url(w, "sprints/"))  # warm session before counting queries
        with django_assert_max_num_queries(16):
            res = client.get(url(w, f"burndown/?sprint={cycle.id}&metric=points"))
        assert res.status_code == 200
        assert res.data["initial_value"] == 50.0


@pytest.mark.django_db
class TestVelocityAndSprintReport:
    def test_velocity_and_sprint_report_with_carryover(self, world):
        w = world
        now = w["now"]
        # Closed sprint 1 (via SprintState + complete_sprint carry-over)
        s1 = Cycle.objects.create(
            name="Sprint 1",
            project=w["project"],
            workspace=w["ws"],
            owned_by=w["admin"],
            start_date=now - timedelta(days=20),
            end_date=now - timedelta(days=10),
        )
        SprintState.objects.create(
            cycle=s1,
            project=w["project"],
            workspace=w["ws"],
            status="active",
            started_at=now - timedelta(days=20, hours=-1),
        )
        # Closed sprint 2 (derived closed by end_date < now)
        s2 = Cycle.objects.create(
            name="Sprint 2",
            project=w["project"],
            workspace=w["ws"],
            owned_by=w["admin"],
            start_date=now - timedelta(days=9),
            end_date=now - timedelta(days=2),
        )
        # Active sprint (must NOT appear in velocity)
        active = Cycle.objects.create(
            name="Sprint 3",
            project=w["project"],
            workspace=w["ws"],
            owned_by=w["admin"],
            start_date=now - timedelta(days=1),
            end_date=now + timedelta(days=6),
        )
        SprintState.objects.create(cycle=active, project=w["project"], workspace=w["ws"], status="active")

        a1 = w["issue"](
            "S1 Done",
            state=w["done"],
            point=5,
            created_at=now - timedelta(days=22),
            completed_at=now - timedelta(days=12),
        )
        a2 = w["issue"]("S1 Carry", state=w["doing"], point=3, created_at=now - timedelta(days=22))
        a3 = w["issue"](
            "S1 Added",
            state=w["done"],
            point=2,
            created_at=now - timedelta(days=15),
            completed_at=now - timedelta(days=11),
        )
        a4 = w["issue"]("S1 Removed", state=w["todo"], point=8, created_at=now - timedelta(days=22))

        for item in (a1, a2, a4):
            w["attach"](item, s1, when=now - timedelta(days=20))
            add_cycle_activity(w["project"], w["ws"], item, s1, when=now - timedelta(days=20), verb="created")
        w["attach"](a3, s1, when=now - timedelta(days=15))
        add_cycle_activity(w["project"], w["ws"], a3, s1, when=now - timedelta(days=15), verb="created")
        CycleIssue.all_objects.filter(cycle=s1, issue=a4).update(deleted_at=now - timedelta(days=14))
        add_cycle_activity(w["project"], w["ws"], a4, s1, when=now - timedelta(days=14), verb="deleted")

        # Complete sprint 1 moving open items to backlog (soft-deletes a2's CycleIssue at completed_at)
        complete_sprint(s1, w["admin"], "backlog")
        SprintState.all_objects.filter(cycle=s1).update(completed_at=now - timedelta(days=10))

        # Sprint 2 items
        b1 = w["issue"](
            "S2 Done",
            state=w["done"],
            point=8,
            created_at=now - timedelta(days=10),
            completed_at=now - timedelta(days=3),
        )
        w["attach"](b1, s2, when=now - timedelta(days=9))

        client = client_for(w["alice"])
        vel = client.get(url(w, "velocity/?limit=7"))
        assert vel.status_code == 200
        assert [s["name"] for s in vel.data["sprints"]] == ["Sprint 1", "Sprint 2"]
        v1, v2 = vel.data["sprints"]
        assert v1["committed_points"] == 16.0  # a1(5) + a2(3) + a4(8)
        assert v1["completed_points"] == 7.0  # a1(5) + a3(2)
        assert v1["committed_count"] == 3
        assert v1["completed_count"] == 2
        assert v2["committed_points"] == 8.0 and v2["completed_points"] == 8.0
        assert vel.data["average_completed_points"] == 7.5

        rep = client.get(url(w, f"sprint-report/?sprint={s1.id}"))
        assert rep.status_code == 200
        assert [i["title"] for i in rep.data["completed"]] == ["S1 Done", "S1 Added"]
        assert [i["title"] for i in rep.data["not_completed"]] == ["S1 Carry"]
        assert [i["title"] for i in rep.data["removed"]] == ["S1 Removed"]
        assert [i["title"] for i in rep.data["added_after_start"]] == ["S1 Added"]
        assert rep.data["completed"][0]["key"] == f"APP-{a1.sequence_id}"
        assert rep.data["completed"][1]["added_after_start"] is True


@pytest.mark.django_db
class TestCreatedVsResolvedAndCumulativeFlow:
    def test_created_vs_resolved_and_cfd(self, world):
        w = world
        now = w["now"]
        d2 = now - timedelta(days=2)
        d1 = now - timedelta(days=1)

        # Old issue created 15 days ago: started in todo, moved to doing on d2, done on d1
        i_old = w["issue"]("Old", state=w["done"], created_at=now - timedelta(days=15), completed_at=d1)
        add_state_activity(w["project"], w["ws"], i_old, w["todo"], w["doing"], when=d2)
        add_state_activity(w["project"], w["ws"], i_old, w["doing"], w["done"], when=d1)

        # New issue created on d1 in backlog, moved to doing today
        i_new = w["issue"]("New", state=w["doing"], created_at=d1)
        add_state_activity(w["project"], w["ws"], i_new, w["backlog"], w["doing"], when=now)

        # Epic must be ignored
        epic_type = IssueType.objects.create(name="Epic", is_epic=True, workspace=w["ws"])
        epic = Issue.objects.create(
            name="Big Epic", project=w["project"], workspace=w["ws"], type=epic_type, state=w["todo"]
        )
        set_created_at(Issue, epic, d1)

        client = client_for(w["alice"])
        cvr = client.get(url(w, "created-vs-resolved/?days=5"))
        assert cvr.status_code == 200
        assert cvr.data["total_created"] == 1  # i_new only (i_old outside 5 days, epic excluded)
        assert cvr.data["total_resolved"] == 1  # i_old resolved on d1
        by_date = {r["date"]: r for r in cvr.data["series"]}
        assert by_date[d1.date().isoformat()]["created"] == 1
        assert by_date[d1.date().isoformat()]["resolved"] == 1

        cfd = client.get(url(w, "cumulative-flow/?days=4"))
        assert cfd.status_code == 200
        c_map = {r["date"]: r for r in cfd.data["series"]}
        d3_str = (now - timedelta(days=3)).date().isoformat()
        d2_str = d2.date().isoformat()
        d1_str = d1.date().isoformat()
        d0_str = now.date().isoformat()

        # d-3: only i_old exists, in unstarted (todo)
        assert c_map[d3_str]["unstarted"] == 1 and c_map[d3_str]["started"] == 0
        # d-2: i_old moved to started (doing)
        assert c_map[d2_str]["started"] == 1 and c_map[d2_str]["unstarted"] == 0
        # d-1: i_old moved to completed (done); i_new created in backlog
        assert c_map[d1_str]["completed"] == 1 and c_map[d1_str]["backlog"] == 1
        # today: i_new moved to started (doing)
        assert c_map[d0_str]["completed"] == 1 and c_map[d0_str]["started"] == 1 and c_map[d0_str]["backlog"] == 0

    def test_cfd_query_count_is_flat(self, world, django_assert_max_num_queries):
        w = world
        for n in range(30):
            w["issue"](f"Issue {n}", state=w["todo"] if n % 2 else w["done"])
        client = client_for(w["alice"])
        client.get(url(w, "sprints/"))  # warm session before counting queries
        with django_assert_max_num_queries(12):
            res = client.get(url(w, "cumulative-flow/?days=30"))
        assert res.status_code == 200
        assert len(res.data["series"]) == 30


@pytest.mark.django_db
class TestBurndownWorkingDays:
    def test_ideal_line_skips_weekends(self, world):
        from datetime import datetime, timezone as tz

        w = world
        start = datetime(2025, 3, 3, 0, 0, tzinfo=tz.utc)  # Monday
        end = datetime(2025, 3, 10, 23, 59, tzinfo=tz.utc)  # next Monday
        cycle = Cycle.objects.create(
            name="Weekend sprint", project=w["project"], workspace=w["ws"], owned_by=w["admin"],
            start_date=start, end_date=end,
        )
        SprintState.objects.create(
            cycle=cycle, project=w["project"], workspace=w["ws"], status="closed",
            started_at=start.replace(hour=9), completed_at=end,
        )
        i1 = w["issue"]("Open", state=w["doing"], point=5, created_at=start - timedelta(days=1))
        w["attach"](i1, cycle, when=start.replace(hour=8))
        add_cycle_activity(w["project"], w["ws"], i1, cycle, when=start.replace(hour=8), verb="created")
        c = client_for(w["alice"])
        plain = c.get(url(w, f"burndown/?sprint={cycle.id}&metric=points")).data["series"]
        skip = c.get(url(w, f"burndown/?sprint={cycle.id}&metric=points&skip_weekends=1")).data["series"]
        assert not any(d["non_working"] for d in plain)
        assert [d["non_working"] for d in skip] == [False] * 5 + [True, True, False]
        # 5 working days: the ideal reaches 0 after Friday and stays flat over the weekend
        assert [d["ideal"] for d in skip[:5]] == [5.0, 4.0, 3.0, 2.0, 1.0]
        assert skip[5]["ideal"] == skip[6]["ideal"] == 0.0
        assert plain[5]["ideal"] > 0


@pytest.mark.django_db
class TestControlChart:
    def test_cycle_time_from_first_started_state(self, world):
        w = world
        now = w["now"]
        i = w["issue"]("Resolved", state=w["done"], created_at=now - timedelta(days=20))
        Issue.all_objects.filter(pk=i.pk).update(completed_at=now - timedelta(days=1))
        add_state_activity(w["project"], w["ws"], i, w["todo"], w["doing"], when=now - timedelta(days=5))
        add_state_activity(w["project"], w["ws"], i, w["doing"], w["done"], when=now - timedelta(days=1))
        j = w["issue"]("No start", state=w["done"], created_at=now - timedelta(days=3))
        Issue.all_objects.filter(pk=j.pk).update(completed_at=now - timedelta(days=2))
        res = client_for(w["alice"]).get(url(w, "control-chart/?days=30"))
        assert res.status_code == 200
        by = {p["issue_name"]: p["days"] for p in res.data["points"]}
        assert by["Resolved"] == 4.0 and by["No start"] == 1.0
        assert res.data["count"] == 2 and res.data["average_days"] == 2.5


@pytest.mark.django_db
class TestTimeInStatus:
    def test_per_item_and_per_status_durations(self, world):
        w = world
        now = w["now"]
        a = w["issue"]("A", state=w["done"], created_at=now - timedelta(days=10))
        add_state_activity(w["project"], w["ws"], a, w["todo"], w["doing"], when=now - timedelta(days=8))
        add_state_activity(w["project"], w["ws"], a, w["doing"], w["done"], when=now - timedelta(days=4))
        b = w["issue"]("B", state=w["doing"], created_at=now - timedelta(days=6))
        add_state_activity(w["project"], w["ws"], b, w["todo"], w["doing"], when=now - timedelta(days=2))
        c = w["issue"]("C", state=w["todo"], created_at=now - timedelta(days=1))
        res = client_for(w["alice"]).get(url(w, "time-in-status/"))
        assert res.status_code == 200
        day = 86400
        by = {i["issue_name"]: i["statuses"] for i in res.data["items"]}
        todo, doing, done = str(w["todo"].id), str(w["doing"].id), str(w["done"].id)
        assert abs(by["A"][todo] - 2 * day) < 5 and abs(by["A"][doing] - 4 * day) < 5
        assert by["A"].get(done, 0) == 0  # done is not counted
        assert abs(by["B"][todo] - 4 * day) < 5
        assert abs(by["C"][todo] - day) < 5 + (timezone_now_skew(now))
        stat = {s["name"]: s for s in res.data["statuses"]}
        assert stat["Todo"]["items"] == 3
        assert stat["In Progress"]["items"] == 2
        assert "Done" not in stat

    def test_sprint_filter_access_and_item_without_history(self, world):
        w = world
        cycle = Cycle.objects.create(
            name="S1", project=w["project"], workspace=w["ws"], owned_by=w["admin"],
            start_date=w["now"] - timedelta(days=3), end_date=w["now"] + timedelta(days=3),
        )
        a = w["issue"]("In sprint", created_at=w["now"] - timedelta(days=2))
        w["issue"]("Outside", created_at=w["now"] - timedelta(days=2))
        w["attach"](a, cycle)
        client = client_for(w["alice"])
        res = client.get(url(w, f"time-in-status/?sprint={cycle.id}"))
        assert [i["issue_name"] for i in res.data["items"]] == ["In sprint"]
        assert res.data["items"][0]["statuses"][str(w["todo"].id)] > 0
        assert client.get(url(w, "time-in-status/?sprint=nope")).status_code == 400
        assert client_for(w["guest"]).get(url(w, "time-in-status/")).status_code == 404
        assert client_for(w["outsider"]).get(url(w, "time-in-status/")).status_code == 404


def timezone_now_skew(now):
    from django.utils import timezone

    return abs((timezone.now() - now).total_seconds())
