# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.db.models import Issue, IssueLabel, IssueType, Label, State
from plane.support.models import SupportDesk
from plane.workitems.models import IssueRelease

from .conftest import client_for, wi_url


def done_issue(w, name, type_name=None, project=None):
    project = project or w["project"]
    state = State.objects.filter(project=project, group="completed").first() or State.objects.create(
        name="Done", group="completed", project=project, workspace=w["ws"]
    )
    kind = IssueType.objects.get_or_create(workspace=w["ws"], name=type_name)[0] if type_name else None
    return Issue.objects.create(name=name, project=project, workspace=w["ws"], state=state, type=kind)


@pytest.mark.django_db
class TestReleaseNotes:
    def setup_release(self, w):
        admin = client_for(w["admin"])
        v = admin.post(wi_url(w, "versions/"), {"name": "2.0"}).json()
        feat = done_issue(w, "Dark mode", "Feature")
        bug = done_issue(w, "Login crash", "Bug")
        task = done_issue(w, "Rotate keys", "Task")
        internal = done_issue(w, "Refactor auth", "Task")
        label = Label.objects.create(name="Internal", project=w["project"], workspace=w["ws"])
        IssueLabel.objects.create(issue=internal, label=label, project=w["project"], workspace=w["ws"])
        for i in (feat, bug, task, internal, w["issue"]):  # w["issue"] is still open
            IssueRelease.objects.create(issue=i, version_id=v["id"], kind="fix", project=w["project"])
        return admin, v

    def test_notes_group_done_items_by_type(self, world):
        admin, v = self.setup_release(world)
        r = admin.get(wi_url(world, f"versions/{v['id']}/notes/"))
        assert r.status_code == 200
        data = r.json()
        titles = {s["title"]: [i["title"] for i in s["items"]] for s in data["sections"]}
        assert titles == {
            "Features": ["Dark mode"],
            "Bug fixes": ["Login crash"],
            "Other": ["Rotate keys", "Refactor auth"],
        }
        assert "Fix login" not in data["markdown"]  # open item is not shipped
        assert "- APP-" in data["markdown"] and "## Bug fixes" in data["markdown"]

    def test_customer_notes_hide_internal_work(self, world):
        admin, v = self.setup_release(world)
        url = wi_url(world, f"versions/{v['id']}/notes/") + "?audience=customer"
        assert admin.get(url).json()["count"] == 0  # APP is not a customer board yet
        SupportDesk.objects.create(project=world["project"], workspace=world["ws"])
        data = admin.get(url).json()
        text = data["markdown"]
        assert "Dark mode" in text and "Login crash" in text
        assert "Refactor auth" not in text  # internal label
        assert "APP-" not in text  # keys are never shown to customers

    def test_notes_are_saved_and_release_stamps_date(self, world):
        admin, v = self.setup_release(world)
        r = admin.patch(wi_url(world, f"versions/{v['id']}/"), {"release_notes": "# 2.0\nHand edited"}, format="json")
        assert r.json()["release_notes"] == "# 2.0\nHand edited"
        r = admin.patch(wi_url(world, f"versions/{v['id']}/"), {"status": "released"}, format="json")
        assert r.json()["status"] == "released" and r.json()["released_at"] and r.json()["release_date"]
        assert r.json()["release_notes"] == "# 2.0\nHand edited"

    def test_outsider_cannot_read_notes(self, world):
        admin, v = self.setup_release(world)
        r = client_for(world["outsider"]).get(wi_url(world, f"versions/{v['id']}/notes/"))
        assert r.status_code == 404
