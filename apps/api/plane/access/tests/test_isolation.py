# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""A customer on one board cannot see another board, the workspace directory or internal notes."""

import pytest

from plane.db.models import Issue

from .conftest import add_comment, client_for

pytestmark = pytest.mark.django_db


def ws_url(w, suffix):
    return f"/api/workspaces/{w['ws'].slug}/{suffix}"


def ids_in(response):
    text = response.content.decode()
    return text


class TestWorkspaceDirectory:
    def test_guest_sees_only_people_on_their_board(self, world):
        r = client_for(world["ctm"]).get(ws_url(world, "members/"))
        assert r.status_code == 200
        seen = {m["member"]["id"] if isinstance(m["member"], dict) else m["member"] for m in r.json()}
        assert seen == {str(world[k].id) for k in ("admin", "staff", "ctm", "ctm2")}

    def test_guest_cannot_open_member_of_another_board(self, world):
        wm = world["ws"].workspace_member.get(member=world["tal"])
        r = client_for(world["ctm"]).get(ws_url(world, f"members/{wm.id}/"))
        assert r.status_code == 404

    def test_guest_cannot_open_profile_of_another_boards_customer(self, world):
        r = client_for(world["ctm"]).get(ws_url(world, f"user-profile/{world['tal'].id}/"))
        assert r.status_code == 404
        r = client_for(world["ctm"]).get(ws_url(world, f"user-profile/{world['ctm2'].id}/"))
        assert r.status_code == 200

    def test_staff_still_see_everyone(self, world):
        r = client_for(world["staff"]).get(ws_url(world, "members/"))
        assert len(r.json()) == 5


class TestBoards:
    def test_guest_lists_only_their_board(self, world):
        r = client_for(world["ctm"]).get(ws_url(world, "projects/"))
        assert [p["identifier"] for p in r.json()] == ["CTM"]

    def test_other_board_is_closed(self, world):
        c = client_for(world["ctm"])
        tal, sup = world["boards"]["TAL"], world["boards"]["SUP"]
        for p in (tal, sup):
            assert c.get(ws_url(world, f"projects/{p.id}/")).status_code in (403, 404)
            assert c.get(ws_url(world, f"projects/{p.id}/issues/")).status_code in (403, 404)
        issue = world["issues"]["TAL"]
        assert c.get(ws_url(world, f"projects/{tal.id}/issues/{issue.id}/")).status_code in (403, 404)
        assert c.get(ws_url(world, f"work-items/TAL-{issue.sequence_id}/")).status_code in (403, 404)

    def test_guest_sees_every_ticket_on_own_board(self, world):
        other = Issue.objects.create(name="raised by staff", project=world["boards"]["CTM"], workspace=world["ws"])
        r = client_for(world["ctm"]).get(ws_url(world, f"work-items/CTM-{other.sequence_id}/"))
        assert r.status_code == 200

    def test_workspace_issue_list_and_search_exclude_other_boards(self, world):
        c = client_for(world["ctm"])
        text = c.get(ws_url(world, "issues/")).content.decode()
        assert "TAL ticket" not in text and "SUP ticket" not in text
        found = c.get(ws_url(world, "search/?search=ticket&workspace_search=true")).content.decode()
        assert "TAL ticket" not in found and "SUP ticket" not in found

    def test_smart_links_and_recent_work(self, world):
        c = client_for(world["ctm"])
        keys = f"TAL-{world['issues']['TAL'].sequence_id},SUP-{world['issues']['SUP'].sequence_id}"
        assert c.get(f"/api/workitems/workspaces/ops/smart-links/?keys={keys}").json() == {}
        r = c.get(f"/api/workitems/workspaces/ops/users/{world['tal'].id}/recent-work/")
        assert "TAL ticket" not in r.content.decode()

    def test_analytics_and_exports_closed(self, world):
        c = client_for(world["ctm"])
        for suffix in ("advance-analytics/?tab=overview", "invitations/"):
            assert c.get(ws_url(world, suffix)).status_code == 403
        assert c.post(ws_url(world, "export-issues/"), {"provider": "csv"}, format="json").status_code == 403

    def test_mention_search_lists_only_board_people(self, world):
        c = client_for(world["ctm"])
        r = c.get(
            ws_url(
                world, f"entity-search/?query_type=user_mention&query=&count=50&project_id={world['boards']['CTM'].id}"
            )
        )
        text = r.content.decode()
        assert str(world["tal"].id) not in text and str(world["ctm2"].id) in text
        r = c.get(ws_url(world, "entity-search/?query_type=user_mention&query=&count=50"))
        assert str(world["tal"].id) not in r.content.decode()

    def test_fork_endpoints_closed_to_guests_on_other_boards(self, world):
        c = client_for(world["ctm"])
        tal = world["boards"]["TAL"]
        issue = world["issues"]["TAL"]
        urls = [
            f"/api/workitems/workspaces/ops/projects/{tal.id}/config/",
            f"/api/workitems/workspaces/ops/projects/{tal.id}/issues/{issue.id}/fields/",
            f"/api/agile/workspaces/ops/projects/{tal.id}/board/",
            f"/api/reports/workspaces/ops/projects/{tal.id}/burndown/",
            f"/api/time/workspaces/ops/projects/{tal.id}/issues/{issue.id}/worklogs/",
            f"/api/checklists/workspaces/ops/projects/{tal.id}/issues/{issue.id}/checklists/",
            f"/api/workflows/workspaces/ops/projects/{tal.id}/",
            f"/api/realtime/workspaces/ops/projects/{tal.id}/auth/",
            "/api/jql/workspaces/ops/filters/",
            "/api/time/workspaces/ops/timesheet/",
            "/api/support/workspaces/ops/customers/",
            "/api/support/workspaces/ops/desks/",
        ]
        for u in urls:
            assert c.get(u).status_code in (403, 404), u
        assert c.post("/api/jql/workspaces/ops/search/", {"jql": "project = TAL"}, format="json").status_code in (
            403,
            404,
        )

    def test_own_board_live_updates_and_customer_fields(self, world):
        c = client_for(world["ctm"])
        ctm = world["boards"]["CTM"]
        issue = world["issues"]["CTM"]
        assert c.get(f"/api/realtime/workspaces/ops/projects/{ctm.id}/auth/").status_code == 200
        r = c.get(f"/api/workitems/workspaces/ops/projects/{ctm.id}/config/")
        assert r.status_code == 200 and r.json()["versions"] == [] and r.json()["components"] == []
        assert c.get(f"/api/workitems/workspaces/ops/projects/{ctm.id}/issues/{issue.id}/fields/").status_code == 200
        ctm.guest_view_all_features = False
        ctm.save()
        assert c.get(f"/api/realtime/workspaces/ops/projects/{ctm.id}/auth/").status_code == 404


class TestComments:
    def url(self, w, key="CTM", suffix=""):
        issue = w["issues"][key]
        return ws_url(w, f"projects/{issue.project_id}/issues/{issue.id}/comments/{suffix}")

    def test_guest_reads_public_and_own_not_internal(self, world):
        add_comment(world, "CTM", world["staff"], "INTERNAL", "secret note")
        add_comment(world, "CTM", world["staff"], "EXTERNAL", "public reply")
        add_comment(world, "CTM", world["ctm"], "INTERNAL", "my own")
        text = client_for(world["ctm"]).get(self.url(world)).content.decode()
        assert "public reply" in text and "my own" in text and "secret note" not in text
        staff_text = client_for(world["staff"]).get(self.url(world)).content.decode()
        assert "secret note" in staff_text and "public reply" in staff_text

    def test_internal_comment_not_retrievable_by_id(self, world):
        c = add_comment(world, "CTM", world["staff"], "INTERNAL", "secret note")
        assert client_for(world["ctm"]).get(self.url(world, suffix=f"{c.id}/")).status_code == 404

    def test_activity_feed_hides_internal_notes(self, world):
        add_comment(world, "CTM", world["staff"], "INTERNAL", "secret note")
        issue = world["issues"]["CTM"]
        r = client_for(world["ctm"]).get(ws_url(world, f"projects/{issue.project_id}/issues/{issue.id}/history/"))
        assert r.status_code == 200 and "secret note" not in r.content.decode()

    def test_guest_comment_is_public_even_if_it_asks_for_internal(self, world):
        r = client_for(world["ctm"]).post(
            self.url(world), {"comment_html": "<p>hi</p>", "access": "INTERNAL"}, format="json"
        )
        assert r.status_code == 201
        assert r.json()["access"] == "EXTERNAL"

    def test_guest_cannot_reply_into_internal_thread(self, world):
        c = add_comment(world, "CTM", world["staff"], "INTERNAL", "secret note")
        r = client_for(world["ctm"]).post(
            self.url(world), {"comment_html": "<p>x</p>", "parent": str(c.id)}, format="json"
        )
        assert r.status_code == 400

    def test_staff_comments_default_internal(self, world):
        r = client_for(world["staff"]).post(self.url(world), {"comment_html": "<p>note</p>"}, format="json")
        assert r.json()["access"] == "INTERNAL"


class TestNotifications:
    def test_internal_note_is_not_announced_to_customers(self, world):
        from plane.bgtasks.notification_task import internal_comment_guests

        ctm = world["boards"]["CTM"]
        note = add_comment(world, "CTM", world["staff"], "INTERNAL")
        public = add_comment(world, "CTM", world["staff"], "EXTERNAL")
        own = add_comment(world, "CTM", world["ctm"], "INTERNAL")
        assert internal_comment_guests(ctm.id, note.pk) == {world["ctm"].id, world["ctm2"].id}
        assert internal_comment_guests(ctm.id, public.pk) == set()
        assert internal_comment_guests(ctm.id, own.pk) == {world["ctm2"].id}
