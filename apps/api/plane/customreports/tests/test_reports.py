# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import datetime

import pytest

from plane.db.models import Issue, IssueAssignee, IssueLabel, Label
from plane.timetracking.models import WorkLog
from plane.workitems.models import CustomFieldValue

from .conftest import client_for


def u(w, suffix=""):
    return f"/api/custom-reports/workspaces/{w['ws'].slug}/reports/{suffix}"


@pytest.fixture
def items(world):
    w = world
    mk = lambda name, **kw: Issue.objects.create(name=name, project=w["project"], workspace=w["ws"], **kw)  # noqa: E731
    a = mk("Epic work", priority="urgent", state=w["todo"], target_date=datetime.date(2026, 12, 20))
    b = mk("Sub one", priority="low", state=w["todo"], parent=a)
    c = mk("Sub two", priority="low", state=w["done"], parent=a)
    d = mk("Other", priority="urgent", state=w["done"])
    IssueAssignee.objects.create(issue=a, assignee=w["member"], project=w["project"], workspace=w["ws"])
    IssueLabel.objects.create(issue=a, label=w["label"], project=w["project"], workspace=w["ws"])
    CustomFieldValue.objects.create(issue=a, field=w["field"], value=4, project=w["project"], workspace=w["ws"])
    WorkLog.objects.create(issue=a, user=w["member"], minutes=90, project=w["project"], workspace=w["ws"])
    return {"a": a, "b": b, "c": c, "d": d}


@pytest.mark.django_db
def test_chart_group_by_priority_and_jql_filter(world, items):
    me = client_for(world["member"])
    r = me.post(u(world, "run/"), {"config": {"kind": "chart", "group_by": "priority", "chart": "pie"}}, format="json")
    assert r.status_code == 200
    assert {g["key"]: g["value"] for g in r.data["groups"]} == {"urgent": 2, "low": 2}
    r = me.post(u(world, "run/"), {"config": {"kind": "chart", "group_by": "state", "jql": "priority = urgent"}}, format="json")
    assert {g["key"]: g["value"] for g in r.data["groups"]} == {"Todo": 1, "Done": 1}
    r = me.post(u(world, "run/"), {"config": {"kind": "chart", "group_by": "assignee", "metric": "sum_time_hours"}}, format="json")
    assert {g["key"]: g["value"] for g in r.data["groups"]}[world["member"].display_name] == 1.5


@pytest.mark.django_db
def test_table_with_formula_columns_and_children_sum(world, items):
    cfg = {
        "kind": "table",
        "columns": ["key", "name", "priority", f"custom:{world['field'].id}"],
        "formulas": [
            {"name": "Sub-items", "formula": "COUNT(children)"},
            {"name": "Score", "formula": 'IF(priority = "urgent", {Customer impact} * 10, 1)'},
            {"name": "Days to due", "formula": "DATEDIFF(due_date, TODAY())"},
        ],
        "jql": "priority = urgent",
        "sort": "key",
    }
    r = client_for(world["member"]).post(u(world, "run/"), {"config": cfg}, format="json")
    assert r.status_code == 200, r.data
    rows = {row["cells"]["name"]: row for row in r.data["rows"]}
    assert rows["Epic work"]["cells"]["formula:Sub-items"] == 2
    assert rows["Epic work"]["cells"]["formula:Score"] == 40
    assert rows["Epic work"]["cells"]["formula:Days to due"] is not None
    assert rows["Other"]["cells"]["formula:Score"] is None  # blank custom field -> blank result
    assert [c["label"] for c in r.data["columns"]][-3:] == ["Sub-items", "Score", "Days to due"]


@pytest.mark.django_db
def test_validation_and_sharing(world, items):
    me, admin, eve = client_for(world["member"]), client_for(world["admin"]), client_for(world["outsider"])
    bad = {"name": "x", "config": {"kind": "table", "formulas": [{"name": "Bad", "formula": "1 +"}]}}
    assert me.post(u(world), bad, format="json").status_code == 400
    assert me.post(u(world), {"name": "x", "config": {"kind": "chart", "group_by": "zzz"}}, format="json").status_code == 400
    r = me.post(u(world), {"name": "Mine", "project": str(world["project"].id), "config": {"kind": "chart", "group_by": "state"}}, format="json")
    assert r.status_code == 201
    rid = r.data["id"]
    assert admin.get(u(world, f"{rid}/")).status_code == 404  # private
    assert me.patch(u(world, f"{rid}/"), {"visibility": "shared"}, format="json").status_code == 200
    assert admin.get(u(world, f"{rid}/run/")).status_code == 200  # shared with the project
    assert admin.patch(u(world, f"{rid}/"), {"name": "hijack"}, format="json").status_code == 403
    assert eve.get(u(world, f"{rid}/")).status_code == 404  # not in the project
    assert eve.post(u(world), {"name": "n", "project": str(world["project"].id), "config": {}}, format="json").status_code == 404
    assert me.delete(u(world, f"{rid}/")).status_code == 204


@pytest.mark.django_db
def test_other_projects_are_not_visible(world, items):
    from plane.db.models import Project, State

    other = Project.objects.create(name="Secret", identifier="SEC", workspace=world["ws"])
    Issue.objects.create(name="Hidden", project=other, workspace=world["ws"], priority="urgent")
    r = client_for(world["member"]).post(u(world, "run/"), {"config": {"kind": "chart", "group_by": "priority"}}, format="json")
    assert sum(g["value"] for g in r.data["groups"]) == 4
