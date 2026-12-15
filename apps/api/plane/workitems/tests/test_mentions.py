# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Smart links (work item keys in text), a person's recent work and the mention search scope."""

import pytest

from plane.db.models import Issue, IssueAssignee, State

from .conftest import client_for


def links_url(w, keys):
    return f"/api/workitems/workspaces/{w['ws'].slug}/smart-links/?keys={keys}"


def recent_url(w, user):
    return f"/api/workitems/workspaces/{w['ws'].slug}/users/{user.id}/recent-work/"


@pytest.mark.django_db
class TestSmartLinks:
    def test_resolves_key_with_state_and_type(self, world):
        issue = world["issue"]
        data = client_for(world["alice"]).get(links_url(world, f"app-{issue.sequence_id}")).json()
        key = f"APP-{issue.sequence_id}"
        assert data[key]["name"] == "Fix login"
        assert data[key]["state"]["group"] == "unstarted"
        assert data[key]["type_id"]
        assert data[key]["project_id"] == str(world["project"].id)

    def test_batch_and_unknown_keys_are_ignored(self, world):
        issue = world["issue"]
        keys = f"APP-{issue.sequence_id},APP-9999,nonsense,APP-"
        data = client_for(world["alice"]).get(links_url(world, keys)).json()
        assert list(data) == [f"APP-{issue.sequence_id}"]

    def test_other_projects_are_not_revealed(self, world):
        key = f"SEC-{world['secret'].sequence_id}"
        assert client_for(world["alice"]).get(links_url(world, key)).json() == {}
        assert key in client_for(world["admin"]).get(links_url(world, key)).json()

    def test_guest_only_sees_own_items(self, world):
        key = f"APP-{world['issue'].sequence_id}"
        assert client_for(world["guest"]).get(links_url(world, key)).json() == {}
        mine = Issue.objects.create(name="Mine", project=world["project"], workspace=world["ws"])
        Issue.objects.filter(pk=mine.pk).update(created_by=world["guest"])
        mine_key = f"APP-{mine.sequence_id}"
        assert mine_key in client_for(world["guest"]).get(links_url(world, f"{key},{mine_key}")).json()

    def test_state_change_is_live(self, world):
        done = State.objects.create(name="Done", group="completed", project=world["project"], workspace=world["ws"])
        issue = world["issue"]
        Issue.objects.filter(pk=issue.pk).update(state=done)
        key = f"APP-{issue.sequence_id}"
        assert client_for(world["alice"]).get(links_url(world, key)).json()[key]["state"]["group"] == "completed"

    def test_requires_workspace_membership(self, world):
        from plane.db.models import WorkspaceMember

        WorkspaceMember.objects.filter(member=world["outsider"]).delete()
        assert client_for(world["outsider"]).get(links_url(world, "APP-1")).status_code == 404


@pytest.mark.django_db
class TestRecentWork:
    def test_assigned_or_created_newest_first_and_limited(self, world):
        alice, ws, project = world["alice"], world["ws"], world["project"]
        for n in range(7):
            issue = Issue.objects.create(name=f"Item {n}", project=project, workspace=ws)
            IssueAssignee.objects.create(issue=issue, assignee=alice, project=project, workspace=ws)
        data = client_for(world["bob"]).get(recent_url(world, alice)).json()
        assert data["total"] == 7
        assert [r["name"] for r in data["results"]] == [f"Item {n}" for n in (6, 5, 4, 3, 2)]

    def test_hides_items_the_viewer_cannot_open(self, world):
        admin = world["admin"]
        # admin created both; alice can only open the one in her project
        Issue.objects.filter(pk__in=[world["issue"].pk, world["secret"].pk]).update(created_by=admin)
        names = [r["name"] for r in client_for(world["alice"]).get(recent_url(world, admin)).json()["results"]]
        assert names == ["Fix login"]
        names = [r["name"] for r in client_for(admin).get(recent_url(world, admin)).json()["results"]]
        assert sorted(names) == ["Fix login", "Hidden"]


@pytest.mark.django_db
class TestMentionSearchScope:
    def search(self, w, user, **params):
        r = client_for(user).get(
            f"/api/workspaces/{w['ws'].slug}/entity-search/", {"query_type": "user_mention", **params}
        )
        assert r.status_code == 200
        return {m["member__id"] for m in r.json()["user_mention"]}

    def test_guest_without_project_only_sees_people_sharing_a_project(self, world):
        found = self.search(world, world["guest"], count=50)
        assert str(world["outsider"].id) not in {str(i) for i in found}
        assert str(world["alice"].id) in {str(i) for i in found}

    def test_member_without_project_still_sees_workspace(self, world):
        found = {str(i) for i in self.search(world, world["alice"], count=50)}
        assert str(world["outsider"].id) in found

    def test_project_scope_lists_project_members_only(self, world):
        found = {str(i) for i in self.search(world, world["alice"], project_id=str(world["project"].id), count=50)}
        assert str(world["outsider"].id) not in found
        assert str(world["bob"].id) in found
