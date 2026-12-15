# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.db.models import Issue, State
from plane.timetracking.models import IssueEstimate, WorkLog
from plane.utils.filters.filterset import IssueFilterSet

from .conftest import client_for, wi_url


def _types(w):
    data = client_for(w["alice"]).get(wi_url(w, "config/")).json()
    return {t["name"]: t["id"] for t in data["types"]}


@pytest.fixture
def tree(world):
    types = _types(world)
    p, ws = world["project"], world["ws"]
    done = State.objects.create(name="Done", group="completed", project=p, workspace=ws)
    doing = State.objects.create(name="Doing", group="started", project=p, workspace=ws)
    epic = Issue.objects.create(name="Payments", project=p, workspace=ws)
    Issue.objects.filter(pk=epic.pk).update(type_id=types["Epic"])
    story = Issue.objects.create(name="Card form", project=p, workspace=ws, parent=epic, state=done)
    task = Issue.objects.create(name="Refunds", project=p, workspace=ws, parent=epic, state=doing)
    sub = Issue.objects.create(name="Refund API", project=p, workspace=ws, parent=task)
    IssueEstimate.objects.create(issue=task, project=p, original_minutes=480)
    WorkLog.objects.create(issue=sub, project=p, user=world["alice"], started_at=sub.created_at, minutes=90)
    return {"epic": epic, "story": story, "task": task, "sub": sub, "types": types}


@pytest.mark.django_db
class TestEpics:
    def test_epic_list_with_rollup(self, world, tree):
        r = client_for(world["alice"]).get(wi_url(world, "epics/"))
        assert r.status_code == 200
        [epic] = r.json()["epics"]
        assert epic["name"] == "Payments" and epic["key"].startswith("APP-")
        up = epic["rollup"]
        assert up["children"] == {"total": 2, "todo": 0, "in_progress": 1, "done": 1}
        assert up["progress"] == 50
        assert up["time"]["original_minutes"] == 480 and up["time"]["spent_minutes"] == 90

    def test_parent_rollup(self, world, tree):
        r = client_for(world["alice"]).get(wi_url(world, f"issues/{tree['task'].id}/rollup/"))
        assert r.json()["children"]["total"] == 1 and r.json()["time"]["spent_minutes"] == 90

    def test_epic_links_cover_subtasks(self, world, tree):
        links = client_for(world["alice"]).get(wi_url(world, "epic-links/")).json()
        epic_id = str(tree["epic"].id)
        assert links[str(tree["story"].id)] == epic_id and links[str(tree["sub"].id)] == epic_id

    def test_epic_filter(self, world, tree):
        fs = IssueFilterSet(data={"epic_id__in": str(tree["epic"].id)}, queryset=Issue.issue_objects.all())
        assert set(fs.qs.values_list("id", flat=True)) == {tree["story"].id, tree["task"].id, tree["sub"].id}

    def test_epic_colour(self, world, tree):
        url = wi_url(world, f"issues/{tree['epic'].id}/fields/")
        c = client_for(world["alice"])
        assert c.patch(url, {"color": "#36B37E"}, format="json").json()["color"] == "#36B37E"
        assert c.patch(url, {"color": "red"}, format="json").status_code == 400
        assert client_for(world["alice"]).get(wi_url(world, "epics/")).json()["epics"][0]["color"] == "#36B37E"

    def test_done_epics_hidden_unless_asked(self, world, tree):
        done = State.objects.get(project=world["project"], name="Done")
        Issue.objects.filter(pk=tree["epic"].pk).update(state=done)
        c = client_for(world["alice"])
        assert c.get(wi_url(world, "epics/")).json()["epics"] == []
        assert len(c.get(wi_url(world, "epics/?include_done=1")).json()["epics"]) == 1

    def test_outsider_404(self, world, tree):
        assert client_for(world["outsider"]).get(wi_url(world, "epics/")).status_code == 404

    def test_epic_children(self, world, tree):
        r = client_for(world["alice"]).get(wi_url(world, f"epics/{tree['epic'].id}/children/"))
        assert r.status_code == 200
        rows = {c["name"]: c for c in r.json()["children"]}
        assert set(rows) == {"Card form", "Refunds"}  # direct children only
        assert rows["Refunds"]["state"]["group"] == "started"
        assert rows["Refunds"]["rollup"]["children"]["total"] == 1
        assert client_for(world["outsider"]).get(wi_url(world, f"epics/{tree['epic'].id}/children/")).status_code == 404
