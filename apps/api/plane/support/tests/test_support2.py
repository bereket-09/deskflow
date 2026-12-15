# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Regions and on-call, knowledge base, customer boards, portal threads, CSAT groups, desk setup command."""

from datetime import datetime, time, timedelta, timezone as tz

import pytest
from django.core.management import call_command

from plane.db.models import IssueAssignee, IssueComment, Project, ProjectMember, State, WorkspaceMember
from plane.support.models import CSATSurvey, Region, SLAPolicy, SupportDesk, TicketChannel
from plane.support.services.regions import on_shift, window_open
from plane.support.services.tickets import create_ticket
from plane.support.tests.conftest import client_for, make_user

pytestmark = pytest.mark.django_db
BASE = "/api/support/workspaces/team"
PORTAL = "/api/support/portal"


def add_agent(setup, email):
    u = make_user(email)
    WorkspaceMember.objects.create(workspace=setup.ws, member=u, role=15)
    ProjectMember.objects.create(project=setup.project, member=u, role=15, workspace=setup.ws)
    return u


# ---------------------------------------------------------------- regions


def test_shift_window_follows_the_region_time_zone(setup):
    apac = Region.objects.create(workspace=setup.ws, code="APAC", time_zone="Asia/Singapore",
                                 shift_start=time(8), shift_end=time(20))
    night = Region.objects.create(workspace=setup.ws, code="NIGHT", time_zone="UTC", shift_start=time(22), shift_end=time(6))
    noon_utc = datetime(2026, 6, 10, 12, 0, tzinfo=tz.utc)  # 20:00 in Singapore: window just closed
    assert not window_open(apac, noon_utc)
    assert window_open(apac, noon_utc - timedelta(hours=1))
    assert window_open(night, datetime(2026, 6, 10, 23, 0, tzinfo=tz.utc))
    assert window_open(night, datetime(2026, 6, 11, 3, 0, tzinfo=tz.utc))
    assert not window_open(night, noon_utc)


def test_moving_between_regions_keeps_history(setup, agent):
    c = client_for(agent)
    emea = c.post(f"{BASE}/regions/", {"code": "emea", "name": "Europe", "time_zone": "Europe/Brussels"}, format="json").json()
    latam = c.post(f"{BASE}/regions/", {"code": "LATAM", "time_zone": "America/Bogota"}, format="json").json()
    assert emea["code"] == "EMEA"
    bob = add_agent(setup, "b@team.test")
    assert c.post(f"{BASE}/regions/{emea['id']}/members/", {"user": str(bob.id), "level": "l2"}, format="json").status_code == 201
    r = c.post(f"{BASE}/regions/{latam['id']}/members/", {"user": str(bob.id), "level": "l1"}, format="json").json()
    assert [m["name"] for m in r["members"]] == [bob.display_name or bob.email]
    regions = {x["code"]: x for x in c.get(f"{BASE}/regions/").json()}
    assert regions["EMEA"]["members"] == []
    assert regions["EMEA"]["history"][0]["level"] == "l2"  # the old membership is closed, not deleted
    # only admins edit; bad input is refused
    assert client_for(bob).post(f"{BASE}/regions/", {"code": "X"}, format="json").status_code == 403
    assert c.post(f"{BASE}/regions/", {"code": "BAD", "time_zone": "Mars/Base"}, format="json").status_code == 400
    assert c.post(f"{BASE}/regions/{emea['id']}/members/", {"user": str(bob.id), "level": "l9"}, format="json").status_code == 400


def test_auto_assignment_picks_the_agent_on_shift_and_prefers_on_call(setup, agent):
    c = client_for(agent)
    day = add_agent(setup, "day@team.test")
    night = add_agent(setup, "night@team.test")
    for u in (agent, day, night):
        client_for(u).patch(f"{BASE}/availability/", {"status": "available"}, format="json")
    c.patch(f"{BASE}/desks/{setup.desk.id}/auto-assign/", {"is_enabled": True}, format="json")
    open_now = Region.objects.create(workspace=setup.ws, code="NOW", time_zone="UTC", shift_start=time(0, 0), shift_end=time(0, 0))
    closed = Region.objects.create(workspace=setup.ws, code="LATER", time_zone="UTC", shift_start=time(0, 0), shift_end=time(0, 1))
    # an empty-range window (start == end) is "always"; make "closed" really closed for any test time
    now = datetime.now(tz.utc)
    closed.shift_start = (now + timedelta(hours=2)).time()
    closed.shift_end = (now + timedelta(hours=3)).time()
    closed.save()
    open_now.shift_start, open_now.shift_end = (now - timedelta(hours=1)).time(), (now + timedelta(hours=1)).time()
    open_now.save()
    c.post(f"{BASE}/regions/{open_now.id}/members/", {"user": str(day.id)}, format="json")
    c.post(f"{BASE}/regions/{closed.id}/members/", {"user": str(night.id)}, format="json")
    t = create_ticket(desk=setup.desk, name="A", description_html="<p>x</p>", contact=setup.alice, channel=TicketChannel.PORTAL)
    assert list(IssueAssignee.objects.filter(issue=t.issue).values_list("assignee_id", flat=True)) == [day.id]
    from plane.db.models import Notification

    note = Notification.objects.get(receiver=day, entity_identifier=t.issue_id)
    assert "assigned to you" in note.title  # the agent is told, in app
    # an explicit on-call slot wins over the rest of the shift
    other = add_agent(setup, "other@team.test")
    client_for(other).patch(f"{BASE}/availability/", {"status": "available"}, format="json")
    c.post(f"{BASE}/regions/{open_now.id}/members/", {"user": str(other.id)}, format="json")
    r = c.post(f"{BASE}/regions/{open_now.id}/shifts/", {"user": str(other.id), "starts_at": (now - timedelta(hours=1)).isoformat(),
              "ends_at": (now + timedelta(hours=1)).isoformat()}, format="json")
    assert r.status_code == 201
    for _ in range(2):
        t = create_ticket(desk=setup.desk, name="B", description_html="<p>x</p>", contact=setup.alice, channel=TicketChannel.PORTAL)
        assert list(IssueAssignee.objects.filter(issue=t.issue).values_list("assignee_id", flat=True)) == [other.id]
    info = c.get(f"{BASE}/regions/on-shift/").json()
    assert info["configured"] and {x["code"] for x in info["regions"]} == {"NOW", "LATER"}
    # nobody on shift (everyone offline except the night agent): fall back instead of leaving it unassigned
    for u in (agent, day, other):
        client_for(u).patch(f"{BASE}/availability/", {"status": "offline"}, format="json")
    t = create_ticket(desk=setup.desk, name="C", description_html="<p>x</p>", contact=setup.alice, channel=TicketChannel.PORTAL)
    assert list(IssueAssignee.objects.filter(issue=t.issue).values_list("assignee_id", flat=True)) == [night.id]


def test_rotation_fills_round_robin_shifts(setup, agent):
    c = client_for(agent)
    a, b = add_agent(setup, "r1@team.test"), add_agent(setup, "r2@team.test")
    region = c.post(f"{BASE}/regions/", {"code": "EMEA"}, format="json").json()
    r = c.post(f"{BASE}/regions/{region['id']}/rotation/", {"users": [str(a.id), str(b.id)], "weeks": 3}, format="json")
    assert r.status_code == 201
    assert [s["user"] for s in r.json()["shifts"]] == [str(a.id), str(b.id), str(a.id)]
    assert c.post(f"{BASE}/regions/{region['id']}/rotation/", {"users": [], "weeks": 3}, format="json").status_code == 400


def test_no_regions_means_no_restriction(setup):
    assert on_shift(setup.ws.id) is None


# ---------------------------------------------------------------- knowledge base


def make_article(c, **kw):
    data = {"title": "Reset your password", "body_html": "<p>Use the forgot password link on the login page.</p>", **kw}
    return c.post(f"{BASE}/kb/articles/", data, format="json").json()


def test_articles_draft_publish_search_and_portal_visibility(setup, agent):
    c = client_for(agent)
    cat = c.post(f"{BASE}/kb/categories/", {"name": "Accounts"}, format="json").json()
    draft = make_article(c, category=cat["id"], desk=str(setup.desk.id))
    assert draft["status"] == "draft" and draft["category_name"] == "Accounts"
    alice = client_for(setup.alice_user)
    url = f"{PORTAL}/{setup.alice.id}/kb/suggest/?q=password+reset"
    assert alice.get(url).json() == []  # drafts never reach clients
    c.patch(f"{BASE}/kb/articles/{draft['id']}/", {"status": "published"}, format="json")
    got = alice.get(url).json()
    assert [a["title"] for a in got] == ["Reset your password"] and "body_html" not in got[0]
    # internal articles are for agents only
    internal = make_article(c, title="Password reset runbook for agents", status="published", is_internal=True)
    assert [a["title"] for a in alice.get(url).json()] == ["Reset your password"]
    assert alice.get(f"{PORTAL}/{setup.alice.id}/kb/{internal['id']}/").status_code == 404
    # opening an article counts a view and returns the body
    r = alice.get(f"{PORTAL}/{setup.alice.id}/kb/{draft['id']}/")
    assert r.status_code == 200 and "forgot password" in r.json()["body_html"]
    assert c.get(f"{BASE}/kb/articles/{draft['id']}/").json()["view_count"] == 1
    # team search and filters; short or empty queries suggest nothing
    assert c.get(f"{BASE}/kb/articles/?q=runbook").json()["total"] == 1
    assert c.get(f"{BASE}/kb/articles/?status=draft").json()["total"] == 0
    assert alice.get(f"{PORTAL}/{setup.alice.id}/kb/suggest/?q=ab").json() == []


def test_suggestions_rank_title_hits_first_and_stay_in_the_workspace(setup, agent):
    c = client_for(agent)
    make_article(c, title="Billing FAQ", body_html="<p>invoice questions and sms credit</p>", status="published")
    make_article(c, title="SMS not delivered", body_html="<p>check carrier</p>", status="published")
    got = client_for(setup.alice_user).get(f"{PORTAL}/{setup.alice.id}/kb/suggest/?q=sms+delivered").json()
    assert [a["title"] for a in got] == ["SMS not delivered", "Billing FAQ"]
    # not signed in as this contact -> not found
    assert client_for(setup.gina_user).get(f"{PORTAL}/{setup.alice.id}/kb/suggest/?q=sms").status_code == 404
    # members only on the team side
    assert client_for(setup.alice_user).get(f"{BASE}/kb/articles/").status_code == 404


# ---------------------------------------------------------------- customer boards and portal threads


def test_customer_can_have_several_boards_and_portal_lists_them(setup, agent):
    c = client_for(agent)
    other = Project.objects.create(name="Acme extras", identifier="AEX", workspace=setup.ws)
    state = State.objects.create(name="Open", group="unstarted", project=other, workspace=setup.ws, default=True)
    SupportDesk.objects.create(project=other, workspace=setup.ws, waiting_state=state, reopen_state=state)
    for p in (setup.project, other):
        assert c.post(f"{BASE}/customers/{setup.acme.id}/boards/", {"project": str(p.id)}, format="json").status_code == 201
    assert len(c.get(f"{BASE}/customers/{setup.acme.id}/boards/").json()) == 2
    boards = client_for(setup.alice_user).get(f"{PORTAL}/{setup.alice.id}/boards/").json()
    by = {b["identifier"]: b for b in boards}
    assert set(by) == {"SUP", "AEX"}
    assert [t["title"] for t in by["SUP"]["tickets"]] == ["Acme: SMS not delivered"]  # not Globex's ticket
    assert by["AEX"]["total_count"] == 0
    # gina's organisation has no boards; bob only sees his own tickets
    assert client_for(setup.gina_user).get(f"{PORTAL}/{setup.gina.id}/boards/").json() == []
    bob_boards = client_for(setup.bob_user).get(f"{PORTAL}/{setup.bob.id}/boards/").json()
    assert [t for b in bob_boards for t in b["tickets"]] == []
    c.delete(f"{BASE}/customers/{setup.acme.id}/boards/?project={other.id}")
    assert len(c.get(f"{BASE}/customers/{setup.acme.id}/boards/").json()) == 1


def test_portal_replies_are_threaded(setup, agent):
    issue = setup.alice_ticket.issue
    top = IssueComment.objects.create(issue=issue, project=setup.project, workspace=setup.ws, actor=agent,
                                      comment_html="<p>Team answer</p>", access="EXTERNAL")
    internal = IssueComment.objects.create(issue=issue, project=setup.project, workspace=setup.ws, actor=agent,
                                           comment_html="<p>secret</p>", access="INTERNAL")
    alice = client_for(setup.alice_user)
    url = f"{PORTAL}/{setup.alice.id}/tickets/{setup.alice_ticket.id}/comments/"
    r1 = alice.post(url, {"body_html": "<p>thanks</p>", "parent": str(top.id)}, format="json")
    assert r1.status_code == 201 and r1.json()["parent"] == str(top.id)
    # reply to a reply attaches to the top-level comment
    r2 = alice.post(url, {"body_html": "<p>and one more</p>", "parent": r1.json()["id"]}, format="json")
    assert r2.json()["parent"] == str(top.id)
    # an internal note (or another ticket's comment) cannot be a parent
    assert alice.post(url, {"body_html": "<p>x</p>", "parent": str(internal.id)}, format="json").status_code == 400
    detail = alice.get(f"{PORTAL}/{setup.alice.id}/tickets/{setup.alice_ticket.id}/").json()
    assert [(c["parent"] is not None) for c in detail["comments"]] == [False, True, True]


# ---------------------------------------------------------------- CSAT groups and desk setup


def test_csat_scores_per_agent_desk_and_client(setup, agent):
    now = datetime.now(tz.utc)
    other = add_agent(setup, "o@team.test")
    IssueAssignee.objects.create(issue=setup.alice_ticket.issue, assignee=agent, project=setup.project, workspace=setup.ws)
    IssueAssignee.objects.create(issue=setup.gina_ticket.issue, assignee=other, project=setup.project, workspace=setup.ws)
    CSATSurvey.objects.create(ticket=setup.alice_ticket, rating=5, responded_at=now)
    CSATSurvey.objects.create(ticket=setup.gina_ticket, rating=2, responded_at=now, comment="slow")
    CSATSurvey.objects.create(ticket=setup.gina_ticket, rating=None)  # unanswered: ignored
    d = client_for(agent).get(f"{BASE}/csat/").json()
    assert d["responses"] == 2 and d["average"] == 3.5 and d["satisfied_percent"] == 50.0
    assert {r["name"]: r["average"] for r in d["by_client"]} == {"Acme": 5.0, "Globex": 2.0}
    assert {r["name"]: r["average"] for r in d["by_agent"]} == {(agent.display_name or agent.email): 5.0, (other.display_name or other.email): 2.0}
    assert len(d["by_desk"]) == 1 and d["by_desk"][0]["responses"] == 2
    assert d["recent"][0]["client"] in ("Acme", "Globex")
    CSATSurvey.objects.filter(rating=2).update(responded_at=now - timedelta(days=40))
    assert client_for(agent).get(f"{BASE}/csat/?days=7").json()["responses"] == 1


def test_setup_support_desk_command_is_idempotent(setup):
    project = Project.objects.create(name="PAiC Support", identifier="PS", workspace=setup.ws)
    State.objects.create(name="In Progress", group="started", project=project, workspace=setup.ws)
    State.objects.create(name="Waiting on customer", group="started", project=project, workspace=setup.ws)
    for _ in range(2):
        call_command("setup_support_desk", workspace="team", project="PS", waiting="Waiting on customer", reopen="In Progress")
    desk = SupportDesk.objects.get(project=project)
    assert desk.waiting_state.name == "Waiting on customer" and desk.reopen_state.name == "In Progress"
    assert SLAPolicy.objects.filter(workspace=setup.ws).count() == 1


# ---------------------------------------------------------------- watchers


def test_watchers_add_list_remove_and_scope(setup, agent):
    from plane.db.models import IssueSubscriber

    issue_id = setup.alice_ticket.issue_id
    bob = add_agent(setup, "w@team.test")
    outsider = make_user("out@elsewhere.test")  # not in the workspace at all
    url = f"{BASE}/issues/{issue_id}/watchers/"
    c = client_for(agent)
    assert c.get(url).json() == []
    r = c.post(url, {"user": str(bob.id)}, format="json")
    assert r.status_code == 201 and [w["user"] for w in r.json()] == [str(bob.id)]
    assert IssueSubscriber.objects.filter(issue_id=issue_id, subscriber=bob).count() == 1
    c.post(url, {"user": str(bob.id)}, format="json")  # adding twice keeps one row
    assert IssueSubscriber.objects.filter(issue_id=issue_id, subscriber=bob).count() == 1
    assert c.post(url, {}, format="json").status_code == 201  # no user = watch it yourself
    # only project members can be added; strangers cannot read or change the list
    assert c.post(url, {"user": str(outsider.id)}, format="json").status_code == 400
    assert client_for(outsider).get(url).status_code == 404
    assert client_for(setup.alice_user).get(url).status_code == 404  # customers never see watchers
    assert [w["user"] for w in c.delete(f"{url}?user={bob.id}").json()] == [str(agent.id)]
