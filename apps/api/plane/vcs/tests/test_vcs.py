# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import json

import pytest

from plane.db.models import Issue, IssueActivity, State
from plane.tests.conftest import django_db_setup  # noqa: F401
from plane.vcs import services
from plane.vcs.models import VcsConnection, VcsLink

from .conftest import (
    SECRET, client_for, gh_post, gl_post, hook_url, make_conn, make_user, mr_payload, pr_payload,
)

pytestmark = pytest.mark.django_db


def links(issue, kind=None):
    qs = VcsLink.objects.filter(issue=issue)
    return qs.filter(kind=kind) if kind else qs


# --- signatures ---------------------------------------------------------------------------------------


class TestSignatures:
    def test_github_good_signature(self, world):
        conn = make_conn(world)
        res = gh_post(conn, "pull_request", pr_payload())
        assert res.status_code == 200 and res.data["links"] >= 1
        conn.refresh_from_db()
        assert conn.last_status == "ok" and conn.last_delivery_at is not None

    def test_github_bad_signature(self, world):
        conn = make_conn(world)
        assert gh_post(conn, "pull_request", pr_payload(), secret="wrong").status_code == 401
        assert gh_post(conn, "pull_request", pr_payload(), signature="sha256=00").status_code == 401
        assert not VcsLink.objects.exists()
        conn.refresh_from_db()
        assert conn.last_delivery_at is None

    def test_github_missing_signature(self, world):
        from rest_framework.test import APIClient

        conn = make_conn(world)
        res = APIClient().post(hook_url(conn), data=json.dumps(pr_payload()), content_type="application/json",
                               HTTP_X_GITHUB_EVENT="pull_request")
        assert res.status_code == 401

    def test_gitlab_good_and_bad_token(self, world):
        conn = make_conn(world, provider="gitlab")
        assert gl_post(conn, "Merge Request Hook", mr_payload()).status_code == 200
        assert gl_post(conn, "Merge Request Hook", mr_payload(iid=4), token="nope").status_code == 401
        assert links(world["issues"][13], "pull_request").count() == 1

    def test_github_signature_does_not_work_on_gitlab_connection(self, world):
        conn = make_conn(world, provider="gitlab")
        assert gh_post(conn, "pull_request", pr_payload()).status_code == 401

    def test_unknown_or_inactive_connection_404(self, world):
        conn = make_conn(world, is_active=False)
        assert gh_post(conn, "pull_request", pr_payload()).status_code == 404

    def test_secret_is_stored_encrypted(self, world):
        conn = make_conn(world)
        assert SECRET not in conn.secret_encrypted and conn.secret == SECRET

    def test_rate_limited(self, world, monkeypatch):
        from plane.vcs import views

        monkeypatch.setattr(views.WebhookThrottle, "get_rate", lambda self: "2/minute")
        conn = make_conn(world)
        codes = [gh_post(conn, "ping", {}, secret="x").status_code for _ in range(4)]
        assert codes[:2] == [401, 401] and codes[-1] == 429


# --- key extraction -----------------------------------------------------------------------------------


class TestKeys:
    def test_extract(self):
        assert services.extract_keys("feature/TAL-12-x") == [("TAL", 12)]
        assert services.extract_keys("fixes tal-12 and Tal-13, tal-12") == [("TAL", 12), ("TAL", 13)]
        assert services.extract_keys("XTAL-1 v2-3") == [("XTAL", 1), ("V2", 3)]
        assert services.extract_keys(None, 5) == []

    def test_branch_create_event(self, world):
        conn = make_conn(world)
        payload = {"ref": "feature/TAL-12-x", "ref_type": "branch", "repository": {"full_name": "acme/app"},
                   "sender": {"login": "dev1"}}
        assert gh_post(conn, "create", payload).status_code == 200
        link = links(world["issues"][12], "branch").get()
        assert link.ref == "feature/TAL-12-x" and link.author == "dev1"

    def test_push_branch_and_commits(self, world):
        conn = make_conn(world)
        payload = {
            "ref": "refs/heads/feature/TAL-12-x",
            "repository": {"full_name": "acme/app", "html_url": "https://github.com/acme/app"},
            "commits": [
                {"id": "a" * 40, "message": "TAL-13 add thing\n\nlong body", "url": "https://github.com/acme/app/commit/aaa",
                 "author": {"name": "Dev One"}, "timestamp": "2026-12-08T09:00:00Z"},
                {"id": "b" * 40, "message": "unrelated chore", "url": "javascript:alert(1)", "author": {"name": "X"}},
            ],
        }
        assert gh_post(conn, "push", payload).status_code == 200
        assert links(world["issues"][12], "branch").count() == 1
        # the branch name also mentions TAL-12, so the unrelated commit links to it
        c12 = links(world["issues"][12], "commit")
        assert c12.count() == 2
        unrelated = c12.get(ref="b" * 40)
        assert unrelated.url == ""  # javascript: URLs are dropped
        c13 = links(world["issues"][13], "commit").get()
        assert c13.title == "TAL-13 add thing" and c13.author == "Dev One" and c13.ref == "a" * 40

    def test_gitlab_push(self, world):
        conn = make_conn(world, provider="gitlab")
        payload = {"ref": "refs/heads/main", "after": "abc", "user_name": "Dev Two",
                   "project": {"path_with_namespace": "acme/app", "web_url": "https://gitlab.example.com/acme/app"},
                   "commits": [{"id": "c" * 40, "message": "Closes TAL-13", "url": "https://gitlab.example.com/c",
                                "author": {"name": "Dev Two"}, "timestamp": "2026-12-08T09:00:00+00:00"}]}
        assert gl_post(conn, "Push Hook", payload).status_code == 200
        assert links(world["issues"][13], "commit").count() == 1

    def test_unknown_project_ignored(self, world):
        conn = make_conn(world)
        assert gh_post(conn, "pull_request", pr_payload(title="ZZZ-1 nothing", head="b")).status_code == 200
        assert not VcsLink.objects.exists()

    def test_unknown_number_ignored(self, world):
        conn = make_conn(world)
        gh_post(conn, "pull_request", pr_payload(title="TAL-999 nothing", head="b"))
        assert not VcsLink.objects.exists()

    def test_other_workspace_ignored(self, world):
        conn = make_conn(world)
        gh_post(conn, "pull_request", pr_payload(title="TAL-12 here"))
        assert links(world["other_issue"]).count() == 0
        assert links(world["issues"][12], "pull_request").count() == 1

    def test_pr_body_and_head_branch(self, world):
        conn = make_conn(world)
        gh_post(conn, "pull_request", pr_payload(title="no key", body="relates to TAL-13", head="b"))
        assert links(world["issues"][13], "pull_request").count() == 1
        gh_post(conn, "pull_request", pr_payload(number=8, title="no key", head="feature/TAL-12-z"))
        assert links(world["issues"][12], "branch").get().ref == "feature/TAL-12-z"

    def test_payload_text_capped_and_plain(self, world):
        conn = make_conn(world)
        title = "TAL-12 <script>alert(1)</script> " + "x" * 1000
        gh_post(conn, "pull_request", pr_payload(title=title))
        link = links(world["issues"][12], "pull_request").get()
        assert len(link.title) <= 255 and "<script>" in link.title  # stored as inert text; the UI renders text only

    def test_bad_json_and_unknown_event(self, world):
        conn = make_conn(world)
        assert gh_post(conn, "pull_request", [1, 2]).status_code == 400
        res = gh_post(conn, "star", {"x": 1})
        assert res.status_code == 200 and res.data["status"] == "ignored"


# --- idempotency and state ----------------------------------------------------------------------------


class TestIdempotentAndState:
    def test_redelivery_adds_nothing(self, world):
        conn = make_conn(world)
        for _ in range(3):
            assert gh_post(conn, "pull_request", pr_payload()).status_code == 200
        assert links(world["issues"][12], "pull_request").count() == 1
        assert links(world["issues"][12], "branch").count() == 1
        push = {"ref": "refs/heads/TAL-12", "repository": {"full_name": "acme/app"},
                "commits": [{"id": "d" * 40, "message": "TAL-12 x"}]}
        for _ in range(2):
            gh_post(conn, "push", push)
        assert links(world["issues"][12], "commit").count() == 1

    def test_pr_state_updates(self, world):
        conn = make_conn(world)
        gh_post(conn, "pull_request", pr_payload(draft=True))
        assert links(world["issues"][12], "pull_request").get().state == "draft"
        gh_post(conn, "pull_request", pr_payload(action="ready_for_review"))
        assert links(world["issues"][12], "pull_request").get().state == "open"
        gh_post(conn, "pull_request", pr_payload(action="closed", state="closed"))
        assert links(world["issues"][12], "pull_request").get().state == "closed"
        gh_post(conn, "pull_request", pr_payload(action="closed", state="closed", merged=True))
        assert links(world["issues"][12], "pull_request").get().state == "merged"
        assert links(world["issues"][12], "pull_request").count() == 1

    def test_gitlab_mr_states(self, world):
        conn = make_conn(world, provider="gitlab")
        gl_post(conn, "Merge Request Hook", mr_payload())
        gl_post(conn, "Merge Request Hook", mr_payload(state="merged"))
        assert links(world["issues"][13], "pull_request").get().state == "merged"


# --- merge smart action -------------------------------------------------------------------------------


class TestMergeAction:
    def merge(self, conn):
        gh_post(conn, "pull_request", pr_payload())
        return gh_post(conn, "pull_request", pr_payload(action="closed", state="closed", merged=True))

    def test_off_by_default(self, world):
        conn = make_conn(world)
        self.merge(conn)
        world["issues"][12].refresh_from_db()
        assert world["issues"][12].state_id == world["todo"].id

    def test_on_moves_item_and_records_activity(self, world):
        conn = make_conn(world, move_on_merge=True)
        self.merge(conn)
        issue = world["issues"][12]
        issue.refresh_from_db()
        assert issue.state_id == world["done"].id
        activity = IssueActivity.objects.filter(issue=issue, field="state").latest("created_at")
        assert "moved by GitHub PR #7 merge" in activity.comment
        assert activity.old_value == "Todo" and activity.new_value == "Done"

    def test_redelivery_does_not_move_again(self, world):
        conn = make_conn(world, move_on_merge=True)
        self.merge(conn)
        issue = world["issues"][12]
        Issue.objects.filter(pk=issue.pk).update(state=world["todo"])
        gh_post(conn, "pull_request", pr_payload(action="closed", state="closed", merged=True))
        issue.refresh_from_db()
        assert issue.state_id == world["todo"].id

    def test_closed_without_merge_does_not_move(self, world):
        conn = make_conn(world, move_on_merge=True)
        gh_post(conn, "pull_request", pr_payload(action="closed", state="closed"))
        world["issues"][12].refresh_from_db()
        assert world["issues"][12].state_id == world["todo"].id

    def test_workflow_can_block_move(self, world):
        from plane.workflows.models import Workflow, WorkflowTransition

        wf = Workflow.objects.create(project=world["tal"], workspace=world["ws"], is_enabled=True)
        other = State.objects.create(name="Review", group="started", project=world["tal"], workspace=world["ws"])
        WorkflowTransition.objects.create(workflow=wf, from_state=world["todo"], to_state=other, name="r",
                                          project=world["tal"], workspace=world["ws"])
        conn = make_conn(world, move_on_merge=True)
        self.merge(conn)
        world["issues"][12].refresh_from_db()
        assert world["issues"][12].state_id == world["todo"].id  # Todo -> Done is not an allowed transition
        assert links(world["issues"][12], "pull_request").get().state == "merged"

    def test_gitlab_merge_activity_text(self, world):
        conn = make_conn(world, provider="gitlab", move_on_merge=True)
        gl_post(conn, "Merge Request Hook", mr_payload(state="merged"))
        issue = world["issues"][13]
        issue.refresh_from_db()
        assert issue.state_id == world["done"].id
        assert "moved by GitLab MR #3 merge" in IssueActivity.objects.filter(issue=issue, field="state").latest("created_at").comment


# --- reading links ------------------------------------------------------------------------------------


class TestReadLinks:
    def url(self, world, n=12):
        return f"/api/vcs/workspaces/team/issues/{world['issues'][n].id}/links/"

    def test_member_reads(self, world):
        conn = make_conn(world)
        gh_post(conn, "pull_request", pr_payload())
        data = client_for(world["member"]).get(self.url(world)).data
        assert data["counts"] == {"branches": 1, "commits": 0, "pull_requests": 1}
        assert data["pull_requests"][0]["state"] == "open" and data["pull_requests"][0]["provider"] == "github"
        assert "secret" not in json.dumps(data)

    def test_guest_cannot_read(self, world):
        conn = make_conn(world)
        gh_post(conn, "pull_request", pr_payload())
        assert client_for(world["guest"]).get(self.url(world)).status_code == 404

    def test_outsider_and_anonymous_cannot_read(self, world):
        from rest_framework.test import APIClient

        stranger = make_user("x@elsewhere.test", "x")
        assert client_for(stranger).get(self.url(world)).status_code == 404
        assert APIClient().get(self.url(world)).status_code in (401, 403)

    def test_empty_when_no_links(self, world):
        data = client_for(world["member"]).get(self.url(world, 13)).data
        assert data["counts"] == {"branches": 0, "commits": 0, "pull_requests": 0}

    def test_deleted_connection_links_hidden(self, world):
        conn = make_conn(world)
        gh_post(conn, "pull_request", pr_payload())
        client_for(world["admin"]).delete(f"/api/vcs/workspaces/team/connections/{conn.id}/")
        assert client_for(world["member"]).get(self.url(world)).data["counts"]["pull_requests"] == 0


# --- connection CRUD ----------------------------------------------------------------------------------


class TestConnections:
    base = "/api/vcs/workspaces/team/connections/"

    def test_admin_creates_and_sees_secret_once(self, world):
        c = client_for(world["admin"])
        res = c.post(self.base, {"provider": "gitlab", "name": "Main", "base_url": "https://gitlab.corp.example/"}, format="json")
        assert res.status_code == 201
        secret = res.data["secret"]
        assert len(secret) >= 32 and res.data["webhook_url"].endswith(f"/api/vcs/hooks/{res.data['id']}/")
        assert res.data["base_url"] == "https://gitlab.corp.example"
        conn = VcsConnection.objects.get(pk=res.data["id"])
        assert conn.secret == secret and secret not in conn.secret_encrypted
        listing = c.get(self.base)
        assert listing.status_code == 200 and "secret" not in listing.data[0]
        assert listing.data[0]["last_delivery_at"] is None

    def test_created_secret_verifies_deliveries(self, world):
        c = client_for(world["admin"])
        res = c.post(self.base, {"provider": "github", "name": "Main"}, format="json")
        conn = VcsConnection.objects.get(pk=res.data["id"])
        assert gh_post(conn, "pull_request", pr_payload(), secret=res.data["secret"]).status_code == 200

    def test_members_and_guests_forbidden(self, world):
        for who in ("member", "guest"):
            c = client_for(world[who])
            assert c.get(self.base).status_code == 403
            assert c.post(self.base, {"provider": "github", "name": "x"}, format="json").status_code == 403
        conn = make_conn(world)
        assert client_for(world["member"]).patch(f"{self.base}{conn.id}/", {"name": "n"}, format="json").status_code == 403
        assert client_for(world["member"]).delete(f"{self.base}{conn.id}/").status_code == 403
        assert client_for(world["member"]).post(f"{self.base}{conn.id}/rotate-secret/").status_code == 403
        assert VcsConnection.objects.filter(pk=conn.pk).exists()

    def test_validation(self, world):
        c = client_for(world["admin"])
        assert c.post(self.base, {"provider": "svn", "name": "x"}, format="json").status_code == 400
        assert c.post(self.base, {"provider": "github", "name": " "}, format="json").status_code == 400
        assert c.post(self.base, {"provider": "github", "name": "x", "base_url": "javascript:1"}, format="json").status_code == 400

    def test_patch_toggle_and_rotate(self, world):
        c = client_for(world["admin"])
        conn = make_conn(world)
        res = c.patch(f"{self.base}{conn.id}/", {"move_on_merge": True, "name": "Renamed"}, format="json")
        assert res.status_code == 200 and res.data["move_on_merge"] is True and res.data["name"] == "Renamed"
        assert c.patch(f"{self.base}{conn.id}/", {"move_on_merge": "yes"}, format="json").status_code == 400
        new = c.post(f"{self.base}{conn.id}/rotate-secret/").data["secret"]
        assert gh_post(conn, "pull_request", pr_payload()).status_code == 401  # old secret stops working
        assert gh_post(conn, "pull_request", pr_payload(), secret=new).status_code == 200

    def test_other_workspace_admin_cannot_touch(self, world):
        conn = make_conn(world)
        c = client_for(world["member"])  # admin of "other" is `member`? member owns it but has no membership row
        assert c.delete(f"{self.base}{conn.id}/").status_code in (403, 404)

    def test_delete_removes_links(self, world):
        conn = make_conn(world)
        gh_post(conn, "pull_request", pr_payload())
        assert client_for(world["admin"]).delete(f"{self.base}{conn.id}/").status_code == 204
        assert not VcsLink.objects.filter(connection=conn).exists()
        assert gh_post(conn, "pull_request", pr_payload()).status_code == 404
