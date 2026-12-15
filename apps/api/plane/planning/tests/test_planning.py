# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from datetime import date

from plane.db.models import IssueRelation
from plane.planning.models import Baseline
from plane.planning.tests.conftest import client_for, url


def link(c, w, pred, succ, **extra):
    return c.post(url(w, "dependencies/"), {"predecessor": str(pred.id), "successor": str(succ.id), **extra}, format="json")


def test_create_dependency_stores_blocked_by_and_reports_pushed_items(world):
    w = world
    c = client_for(w["member"])
    w["b"].start_date = date(2026, 1, 8)  # starts before Design ends
    w["b"].save()
    link(c, w, w["b"], w["c"])
    r = link(c, w, w["a"], w["b"], lag_days=2)
    assert r.status_code == 201, r.content
    rel = IssueRelation.objects.get(issue=w["b"], related_issue=w["a"])
    assert rel.relation_type == "blocked_by"
    assert r.data["relation"]["lag_days"] == 2
    moves = {m["id"]: m for m in r.data["moves"]}
    assert moves[str(w["b"].id)]["start_date"] == "2026-01-12"  # day after Design + 2 days lag
    assert moves[str(w["b"].id)]["previous_start_date"] == "2026-01-08"
    assert str(w["c"].id) in moves  # successor of Build is pushed too once linked
    assert Baseline.objects.count() == 0


def test_circular_and_self_links_are_rejected(world):
    w = world
    c = client_for(w["member"])
    assert link(c, w, w["a"], w["b"]).status_code == 201
    assert link(c, w, w["b"], w["a"]).status_code == 400
    assert link(c, w, w["a"], w["a"]).status_code == 400


def test_overlay_lists_relations_milestones_and_critical_items(world):
    w = world
    c = client_for(w["member"])
    link(c, w, w["a"], w["b"])
    link(c, w, w["b"], w["c"])
    assert c.put(url(w, f"issues/{w['c'].id}/milestone/")).status_code == 200
    data = c.get(url(w, "overlay/")).data
    assert len(data["relations"]) == 2
    assert data["milestones"] == [str(w["c"].id)]
    assert set(data["critical"]) == {str(w["a"].id), str(w["b"].id), str(w["c"].id)}
    assert c.delete(url(w, f"issues/{w['c'].id}/milestone/")).data["is_milestone"] is False
    assert c.get(url(w, "overlay/")).data["milestones"] == []


def test_lag_update_and_delete(world):
    w = world
    c = client_for(w["member"])
    rid = link(c, w, w["a"], w["b"]).data["relation"]["id"]
    r = c.patch(url(w, f"dependencies/{rid}/"), {"lag_days": 3}, format="json")
    assert r.status_code == 200 and r.data["lag_days"] == 3
    assert c.patch(url(w, f"dependencies/{rid}/"), {"lag_days": 9999}, format="json").status_code == 400
    assert c.delete(url(w, f"dependencies/{rid}/")).status_code == 204
    assert c.get(url(w, "overlay/")).data["relations"] == []


def test_cascade_endpoint_is_read_only(world):
    w = world
    c = client_for(w["member"])
    link(c, w, w["a"], w["b"])
    link(c, w, w["b"], w["c"])
    w["a"].target_date = date(2026, 1, 20)
    w["a"].save()
    r = c.post(url(w, "cascade/"), {"ids": [str(w["a"].id)]}, format="json")
    assert {m["id"] for m in r.data["moves"]} == {str(w["b"].id), str(w["c"].id)}
    w["b"].refresh_from_db()
    assert w["b"].start_date == date(2026, 1, 10)


def test_guests_read_but_cannot_write_and_outsiders_see_nothing(world):
    w = world
    g, e = client_for(w["guest"]), client_for(w["outsider"])
    assert g.get(url(w, "overlay/")).status_code == 200
    assert link(g, w, w["a"], w["b"]).status_code == 404
    assert e.get(url(w, "overlay/")).status_code == 404
    assert e.post(url(w, "baselines/"), {"name": "x"}, format="json").status_code == 404


def test_baseline_snapshot_and_slippage(world):
    w = world
    c = client_for(w["member"])
    r = c.post(url(w, "baselines/"), {"name": "Plan v1"}, format="json")
    assert r.status_code == 201 and r.data["item_count"] == 3
    bid = r.data["id"]
    w["b"].target_date = date(2026, 1, 20)  # four days late
    w["b"].save()
    w["c"].target_date = date(2026, 1, 17)  # one day early
    w["c"].save()
    d = c.get(url(w, f"baselines/{bid}/")).data
    by = {i["issue"]: i for i in d["items"]}
    assert by[str(w["b"].id)]["finish_slip_days"] == 4
    assert by[str(w["b"].id)]["baseline_target_date"] == "2026-01-16"
    assert by[str(w["c"].id)]["finish_slip_days"] == -1
    assert d["summary"] == {"late": 1, "early": 1, "on_track": 1, "worst_slip_days": 4}
    assert c.post(url(w, "baselines/"), {"name": " "}, format="json").status_code == 400
    assert c.delete(url(w, f"baselines/{bid}/")).status_code == 204
    assert c.get(url(w, "baselines/")).data["results"] == []


def test_workload_spreads_estimates_over_weeks_and_hides_from_guests(world):
    from plane.db.models import IssueAssignee
    from plane.timetracking.models import IssueEstimate

    w = world
    IssueAssignee.objects.create(issue=w["a"], assignee=w["member"], project=w["project"], workspace=w["ws"])
    IssueEstimate.objects.create(issue=w["a"], original_minutes=600, project=w["project"], workspace=w["ws"])
    c = client_for(w["member"])
    r = c.get(f"/api/planning/workspaces/{w['ws'].slug}/workload/?from=2026-01-05&weeks=2")
    assert r.status_code == 200
    person = next(p for p in r.data["people"] if p["user"] == str(w["member"].id))
    assert person["minutes"] == [600, 0]
    g = client_for(w["guest"]).get(f"/api/planning/workspaces/{w['ws'].slug}/workload/?from=2026-01-05")
    assert g.data["people"] == []


def test_workload_uses_sprint_dates_when_item_has_none(world):
    # Jira-like: an undated item in a sprint counts over the sprint's dates, not as "no dates"
    from plane.db.models import Cycle, CycleIssue, IssueAssignee
    from plane.timetracking.models import IssueEstimate

    w = world
    item = w["a"]
    item.start_date = item.target_date = None
    item.save()
    sprint = Cycle.objects.create(
        name="S1", project=w["project"], workspace=w["ws"],
        start_date=date(2026, 1, 12), end_date=date(2026, 1, 18), owned_by=w["member"],
    )
    CycleIssue.objects.create(cycle=sprint, issue=item, project=w["project"], workspace=w["ws"])
    IssueAssignee.objects.create(issue=item, assignee=w["member"], project=w["project"], workspace=w["ws"])
    IssueEstimate.objects.create(issue=item, original_minutes=300, project=w["project"], workspace=w["ws"])
    r = client_for(w["member"]).get(f"/api/planning/workspaces/{w['ws'].slug}/workload/?from=2026-01-05&weeks=2")
    person = next(p for p in r.data["people"] if p["user"] == str(w["member"].id))
    assert person["minutes"] == [0, 300]
    assert r.data["unplanned_minutes"] == 0


def test_timeline_shows_undated_sprint_items_on_sprint_dates(world):
    from plane.db.models import Cycle, CycleIssue

    w = world
    item = w["a"]
    item.start_date = item.target_date = None
    item.save()
    sprint = Cycle.objects.create(
        name="S1", project=w["project"], workspace=w["ws"],
        start_date=date(2026, 2, 2), end_date=date(2026, 2, 13), owned_by=w["member"],
    )
    CycleIssue.objects.create(cycle=sprint, issue=item, project=w["project"], workspace=w["ws"])
    r = client_for(w["member"]).get(f"/api/planning/workspaces/{w['ws'].slug}/timeline/")
    row = next(x for x in r.data["results"] if x["id"] == str(item.id))
    assert row["start_date"] == "2026-02-02" and row["target_date"] == "2026-02-13"
    assert row["from_sprint"] is True


def test_timeline_lists_an_item_once_on_its_latest_sprint(world):
    from plane.db.models import Cycle, CycleIssue

    w = world
    item = w["a"]
    item.start_date = item.target_date = None
    item.save()
    for n, (s, e) in enumerate(((date(2026, 2, 2), date(2026, 2, 13)), (date(2026, 2, 16), date(2026, 2, 27)))):
        cyc = Cycle.objects.create(
            name=f"S{n}", project=w["project"], workspace=w["ws"], start_date=s, end_date=e, owned_by=w["member"]
        )
        ci = CycleIssue.objects.create(cycle=cyc, issue=item, project=w["project"], workspace=w["ws"])
        if n == 0:
            ci.delete()  # moved out of the first sprint (soft delete keeps the row)
    r = client_for(w["member"]).get(f"/api/planning/workspaces/{w['ws'].slug}/timeline/")
    rows = [x for x in r.data["results"] if x["id"] == str(item.id)]
    assert len(rows) == 1 and rows[0]["start_date"] == "2026-02-16"
