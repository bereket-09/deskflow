# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Backlog rows as Jira shows them: epic chip, time progress, and sprint header totals."""

import pytest

from plane.agile.tests.conftest import client_for, url
from plane.db.models import CycleIssue, Issue, IssueAssignee, IssueType, State
from plane.timetracking.models import IssueEstimate, WorkLog
from plane.workitems.models import IssueExtra


def estimate(w, issue, original=None, remaining=None):
    return IssueEstimate.objects.create(
        issue=issue, project=w["project"], workspace=w["ws"], original_minutes=original, remaining_minutes=remaining
    )


def log(w, issue, minutes):
    return WorkLog.objects.create(issue=issue, project=w["project"], workspace=w["ws"], user=w["alice"], minutes=minutes)


def make_epic(w, name="Payments", color=""):
    kind = IssueType.objects.create(workspace=w["ws"], name="Epic", is_epic=True)
    epic = Issue.objects.create(name=name, project=w["project"], workspace=w["ws"], state=w["todo"], type=kind)
    if color:
        IssueExtra.objects.create(issue=epic, project=w["project"], workspace=w["ws"], color=color)
    return epic


def items(w, target):
    return client_for(w["alice"]).get(url(w, f"backlog/items/?sprint={target}")).data["items"]


@pytest.mark.django_db
class TestRowFields:
    def test_epic_and_time_fields(self, world):
        w = world
        epic = make_epic(w, color="#112233")
        story = w["issue"]("story", cycle=w["active"])
        Issue.objects.filter(pk=story.pk).update(parent=epic)
        sub = w["issue"]("sub", cycle=w["active"])
        Issue.objects.filter(pk=sub.pk).update(parent=story)
        loose = w["issue"]("loose", cycle=w["active"])
        estimate(w, story, original=480, remaining=360)
        log(w, story, 120)
        log(w, story, 30)
        estimate(w, sub, original=240)
        log(w, sub, 60)
        rows = {r["name"]: r for r in items(w, w["active"].id)}
        key = f"APP-{epic.sequence_id}"
        assert rows["story"]["epic"] == {"id": str(epic.id), "key": key, "name": "Payments", "color": "#112233"}
        assert rows["story"]["parent_id"] == str(epic.id)
        # a sub-task shows its grandparent epic, while its parent stays the story
        assert rows["sub"]["epic"]["id"] == str(epic.id) and rows["sub"]["parent_id"] == str(story.id)
        assert rows["loose"]["epic"] is None
        assert rows["story"]["time"] == {"original_minutes": 480, "remaining_minutes": 360, "spent_minutes": 150}
        # no stored remaining: original minus logged, like the detail page
        assert rows["sub"]["time"] == {"original_minutes": 240, "remaining_minutes": 180, "spent_minutes": 60}
        assert rows["loose"]["time"] == {"original_minutes": None, "remaining_minutes": None, "spent_minutes": 0}

    def test_epic_without_colour_gets_palette_colour(self, world):
        w = world
        epic = make_epic(w)
        story = w["issue"]("story", cycle=w["active"])
        Issue.objects.filter(pk=story.pk).update(parent=epic)
        assert items(w, w["active"].id)[0]["epic"]["color"].startswith("#")

    def test_epics_are_not_rows(self, world):
        w = world
        epic = make_epic(w)
        CycleIssue.objects.create(issue=epic, cycle=w["active"], project=w["project"], workspace=w["ws"])
        assert items(w, w["active"].id) == []

    def test_query_count_is_flat_with_epics_and_time(self, world):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        w = world
        epic = make_epic(w)

        def add(count):
            for n in range(count):
                issue = w["issue"](f"i{n}", cycle=w["active"])
                Issue.objects.filter(pk=issue.pk).update(parent=epic)
                estimate(w, issue, original=60)
                log(w, issue, 10)

        def measure():
            with CaptureQueriesContext(connection) as ctx:
                res = client_for(w["alice"]).get(url(w, f"backlog/items/?sprint={w['active'].id}"))
            return len(ctx), len(res.data["items"])

        add(3)
        few, n_few = measure()
        add(30)
        many, n_many = measure()
        assert (n_few, n_many) == (3, 33)
        assert few == many
        assert many <= 40


@pytest.mark.django_db
class TestSprintTotals:
    def test_totals_by_category_and_assignees(self, world):
        w = world
        started = State.objects.create(name="Doing", group="started", project=w["project"], workspace=w["ws"])
        a = w["issue"]("a", cycle=w["active"])
        b = w["issue"]("b", state=started, cycle=w["active"])
        c = w["issue"]("c", state=w["done"], cycle=w["active"])
        d = w["issue"]("d", cycle=w["active"])
        w["issue"]("elsewhere", cycle=w["future"])
        for issue, minutes in ((a, 180), (b, 600), (c, 480), (d, 60)):
            estimate(w, issue, original=minutes)
        for issue, user in ((a, w["alice"]), (b, w["alice"]), (c, w["admin"])):
            IssueAssignee.objects.create(issue=issue, assignee=user, project=w["project"], workspace=w["ws"])
        sprints = client_for(w["alice"]).get(url(w, "backlog/")).data["sprints"]
        active = next(s for s in sprints if s["id"] == str(w["active"].id))
        assert active["time_by_category"] == {"todo": 240, "in_progress": 600, "done": 480}
        assert active["time_estimate_minutes"] == 1320
        assert sorted(active["assignee_ids"]) == sorted([str(w["alice"].id), str(w["admin"].id)])
        future = next(s for s in sprints if s["id"] == str(w["future"].id))
        assert future["time_by_category"] == {"todo": 0, "in_progress": 0, "done": 0} and future["assignee_ids"] == []

    def test_summary_query_count_is_flat(self, world):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        w = world

        def add(count):
            for n in range(count):
                issue = w["issue"](f"i{n}", cycle=w["active"] if n % 2 else w["future"])
                estimate(w, issue, original=30)
                IssueAssignee.objects.create(issue=issue, assignee=w["alice"], project=w["project"], workspace=w["ws"])

        def measure():
            with CaptureQueriesContext(connection) as ctx:
                client_for(w["alice"]).get(url(w, "backlog/"))
            return len(ctx)

        add(2)
        few = measure()
        add(20)
        assert measure() == few
