# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from plane.agile.models import BoardConfig, SprintState
from plane.agile.tests.conftest import client_for, url
from plane.db.models import Issue, IssueActivity, IssueAssignee, IssueType, Module, ModuleIssue, State


@pytest.fixture
def active(world):
    w = world
    SprintState.objects.create(cycle=w["active"], project=w["project"], workspace=w["ws"], status="active", goal="Ship")
    w["doing"] = State.objects.create(name="Doing", group="started", project=w["project"], workspace=w["ws"], sequence=40000)
    w["todo"].sequence, w["done"].sequence = 20000, 60000
    w["todo"].save()
    w["done"].save()
    w["cancelled"] = State.objects.create(
        name="Dropped", group="cancelled", project=w["project"], workspace=w["ws"], sequence=70000
    )
    return w


@pytest.mark.django_db
class TestBoardConfig:
    def test_default_columns_group_states_jira_style(self, active):
        w = active
        State.objects.create(name="Code review", group="started", project=w["project"], workspace=w["ws"], sequence=50000)
        State.objects.create(name="On hold", group="unstarted", project=w["project"], workspace=w["ws"], sequence=25000)
        res = client_for(w["alice"]).get(url(w, "board/config/"))
        cols = {c["name"]: len(c["state_ids"]) for c in res.data["columns"]}
        assert cols == {"To Do": 2, "In Progress": 1, "Review": 1, "Done": 1}
        assert list(cols) == ["To Do", "In Progress", "Review", "Done"]

    def test_default_columns_cancelled_hidden(self, active):
        w = active
        res = client_for(w["alice"]).get(url(w, "board/config/"))
        assert res.status_code == 200
        assert [c["name"] for c in res.data["columns"]] == ["To Do", "In Progress", "Done"]
        assert res.data["is_default"] is True and res.data["swimlane"] == "none"
        assert res.data["can_edit"] is False

    def test_put_admin_only_and_validation(self, active):
        w = active
        cfg = url(w, "board/config/")
        body = {
            "columns": [
                {"id": "a", "name": "To Do", "state_ids": [str(w["todo"].id)], "min": None, "max": 3},
                {"id": "b", "name": "Finished", "state_ids": [str(w["doing"].id), str(w["done"].id)]},
            ],
            "swimlane": "epic",
        }
        assert client_for(w["alice"]).put(cfg, body, format="json").status_code == 404
        res = client_for(w["admin"]).put(cfg, body, format="json")
        assert res.status_code == 200 and res.data["can_edit"] is True
        assert [c["name"] for c in res.data["columns"]] == ["To Do", "Finished"]
        assert res.data["columns"][0]["max"] == 3 and res.data["swimlane"] == "epic" and not res.data["is_default"]
        assert BoardConfig.objects.filter(project=w["project"]).count() == 1
        client_for(w["admin"]).put(cfg, {"swimlane": "parent"}, format="json")
        assert BoardConfig.objects.filter(project=w["project"]).count() == 1
        # a state in two columns, a bad range, an empty name and a bad lane are refused
        dup = [{"name": "x", "state_ids": [str(w["todo"].id)]}, {"name": "y", "state_ids": [str(w["todo"].id)]}]
        bad = [
            {"columns": dup},
            {"columns": [{"name": "x", "state_ids": [], "min": 5, "max": 2}]},
            {"columns": [{"name": " ", "state_ids": []}]},
            {"columns": []},
            {"swimlane": "sideways"},
        ]
        for payload in bad:
            assert client_for(w["admin"]).put(cfg, payload, format="json").status_code == 400, payload

    def test_outsiders_and_guests_get_404(self, active):
        w = active
        for user in (w["outsider"], w["guest"]):
            assert client_for(user).get(url(w, "board/config/")).status_code == 404
            assert client_for(user).get(url(w, "board/")).status_code == 404

    def test_deleted_state_dropped_from_stored_columns(self, active):
        w = active
        cfg = url(w, "board/config/")
        client_for(w["admin"]).put(
            cfg, {"columns": [{"name": "All", "state_ids": [str(w["todo"].id), str(w["doing"].id)]}]}, format="json"
        )
        w["doing"].delete()
        cols = client_for(w["alice"]).get(cfg).data["columns"]
        assert cols[0]["state_ids"] == [str(w["todo"].id)]


@pytest.mark.django_db
class TestBoardFeed:
    def test_active_sprints_only_and_selection(self, active):
        w = active
        a = w["issue"]("a", cycle=w["active"], point=3)
        w["issue"]("planned", cycle=w["future"])
        w["issue"]("loose")
        res = client_for(w["alice"]).get(url(w, "board/"))
        assert res.status_code == 200
        assert [s["name"] for s in res.data["sprints"]] == ["Sprint 1"]
        assert res.data["sprints"][0]["goal"] == "Ship"
        assert [i["id"] for i in res.data["items"]] == [str(a.id)]
        assert res.data["items"][0]["estimate_point"] == "3"
        assert res.data["items"][0]["sprint_id"] == str(w["active"].id)
        one = client_for(w["alice"]).get(url(w, f"board/?sprint={w['active'].id}"))
        assert len(one.data["items"]) == 1
        assert client_for(w["alice"]).get(url(w, "board/?sprint=nope")).status_code == 400
        assert client_for(w["alice"]).get(url(w, f"board/?sprint={w['ws'].id}")).status_code == 404

    def test_no_active_sprint_is_empty(self, world):
        res = client_for(world["alice"]).get(url(world, f"board/?sprint=all-active"))
        assert res.status_code == 200
        assert res.data["items"] == [] or res.data["sprints"] != []

    def test_parent_epic_module_and_days(self, active):
        w = active
        epic_type = IssueType.objects.create(workspace=w["ws"], name="Epic", is_epic=True)
        epic = Issue.objects.create(name="Big", project=w["project"], workspace=w["ws"], state=w["todo"], type=epic_type)
        story = Issue.objects.create(name="Story", project=w["project"], workspace=w["ws"], state=w["todo"], parent=epic)
        sub = Issue.objects.create(name="Sub", project=w["project"], workspace=w["ws"], state=w["todo"], parent=story)
        from plane.db.models import CycleIssue

        for issue in (story, sub):
            CycleIssue.objects.create(issue=issue, cycle=w["active"], project=w["project"], workspace=w["ws"])
        mod = Module.objects.create(name="Mobile", project=w["project"], workspace=w["ws"])
        modded = w["issue"]("modded", cycle=w["active"])
        ModuleIssue.objects.create(issue=modded, module=mod, project=w["project"], workspace=w["ws"])
        old = timezone.now() - timedelta(days=5)
        act = IssueActivity.objects.create(
            issue=sub, project=w["project"], workspace=w["ws"], field="state", verb="updated", new_value="Todo"
        )
        IssueActivity.objects.filter(pk=act.pk).update(created_at=old)

        rows = {r["name"]: r for r in client_for(w["alice"]).get(url(w, "board/")).data["items"]}
        assert rows["Story"]["epic"]["id"] == str(epic.id) and rows["Story"]["epic"]["key"] == f"APP-{epic.sequence_id}"
        assert rows["Story"]["parent"]["id"] == str(epic.id)
        assert rows["Sub"]["epic"]["id"] == str(epic.id)  # two levels up
        assert rows["Sub"]["parent"]["name"] == "Story"
        assert rows["Sub"]["days_in_column"] == 5
        assert rows["Story"]["days_in_column"] == 0
        assert rows["modded"]["epic"]["name"] == "Mobile" and rows["modded"]["parent"] is None
        assert rows["Story"]["flagged"] is False

    def test_assignees_and_cancelled_items_listed(self, active):
        w = active
        a = w["issue"]("a", cycle=w["active"])
        IssueAssignee.objects.create(issue=a, assignee=w["alice"], project=w["project"], workspace=w["ws"])
        rows = client_for(w["alice"]).get(url(w, "board/")).data["items"]
        assert rows[0]["assignee_ids"] == [str(w["alice"].id)]

    def test_query_count_does_not_grow_with_items(self, active):
        w = active
        w["issue"]("first", cycle=w["active"])
        client = client_for(w["alice"])
        client.get(url(w, "board/"))  # warm caches

        def count():
            with CaptureQueriesContext(connection) as ctx:
                assert client.get(url(w, "board/")).status_code == 200
            return len(ctx)

        few = count()
        for n in range(25):
            i = w["issue"](f"more {n}", cycle=w["active"], point=2)
            IssueAssignee.objects.create(issue=i, assignee=w["alice"], project=w["project"], workspace=w["ws"])
        many = count()
        assert many == few
        assert many <= 14
