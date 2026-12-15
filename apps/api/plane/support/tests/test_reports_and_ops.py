# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from datetime import datetime, timedelta, timezone as tz

import pytest
from django.core import mail

from plane.db.models import Issue, IssueAssignee, IssueComment
from plane.support.models import CSATSurvey, SLACalendar, SLAPolicy, SLATarget, SupportTicket
from plane.support.services.csat import send_survey_if_resolved
from plane.support.services.sla import refresh_sla
from plane.support.services.tickets import create_ticket
from plane.support.models import TicketChannel
from plane.support.tests.conftest import client_for, make_user
from plane.support.tests.test_sla import FRIDAY_4PM, started, state_change

pytestmark = pytest.mark.django_db
BASE = "/api/support/workspaces/team"


def all_day_policy(s, fr=60, res=240):
    cal = SLACalendar.objects.create(workspace=s.ws, name="24/7", is_24x7=True)
    p = SLAPolicy.objects.create(workspace=s.ws, name="P", calendar=cal)
    SLATarget.objects.create(policy=p, priority="medium", tier="", first_response_minutes=fr, resolution_minutes=res)


def test_dashboard_numbers(setup, agent):
    all_day_policy(setup)
    now = datetime.now(tz.utc)
    a = started(setup.alice_ticket, now - timedelta(hours=5))
    g = started(setup.gina_ticket, now - timedelta(hours=4))
    IssueAssignee.objects.create(issue=a.issue, assignee=agent, project=setup.project, workspace=setup.ws)
    # alice: answered in 30 minutes, resolved after 2 hours, reopened once
    SupportTicket.objects.filter(pk=a.pk).update(first_response_at=a.issue.created_at + timedelta(minutes=30))
    state_change(a, a.issue.created_at + timedelta(hours=2), setup.open_state, setup.done)
    state_change(a, a.issue.created_at + timedelta(hours=3), setup.done, setup.open_state)
    state_change(a, a.issue.created_at + timedelta(hours=3, minutes=30), setup.open_state, setup.done)
    refresh_sla(a)
    refresh_sla(g)  # never answered, 4 hours > 60 minute target
    r = client_for(agent).get(f"{BASE}/support-dashboard/?desk={setup.desk.id}&days=7")
    assert r.status_code == 200
    d = r.json()
    assert d["totals"]["created"] == 2 and d["totals"]["open"] == 1 and d["totals"]["breached"] == 1
    assert d["sla"]["first_response_compliance"] == 50.0  # alice met, gina breached
    assert d["sla"]["avg_first_response_minutes"] == 30.0
    assert d["sla"]["reopen_rate"] == 100.0
    assert sum(v["created"] for v in d["volume"]) == 2
    assert d["by_agent"][0]["handled"] == 1


def test_monthly_report_and_csv(setup, agent):
    all_day_policy(setup)
    t = started(setup.alice_ticket, datetime(2026, 11, 10, 9, 0, tzinfo=tz.utc))
    Issue.objects.filter(pk=t.issue_id).update(name="=HYPERLINK(evil)")
    refresh_sla(t, now=datetime(2026, 11, 30, tzinfo=tz.utc))
    c = client_for(agent)
    r = c.get(f"{BASE}/reports/sla-monthly/?customer={setup.acme.id}&month=2026-11")
    assert r.json()["summary"]["tickets"] == 1 and r.json()["summary"]["breached"] == 1
    assert c.get(f"{BASE}/reports/sla-monthly/?customer={setup.acme.id}&month=2026-10").json()["summary"]["tickets"] == 0
    csv_text = c.get(f"{BASE}/reports/sla-monthly/?customer={setup.acme.id}&month=2026-11&export=csv").content.decode()
    assert "'=HYPERLINK(evil)" in csv_text
    assert c.get(f"{BASE}/reports/sla-monthly/?customer={setup.acme.id}&month=nope").status_code == 400


def test_handover_lists_urgent_and_notes(setup, agent):
    all_day_policy(setup)
    Issue.objects.filter(pk=setup.alice_ticket.issue_id).update(priority="urgent")
    c = client_for(agent)
    assert c.post(f"{BASE}/desks/{setup.desk.id}/handover/", {"body": "Watch the Acme SMS gateway"}, format="json").status_code == 201
    d = c.get(f"{BASE}/desks/{setup.desk.id}/handover/").json()
    assert [t["id"] for t in d["p1_p2_open"]] == [str(setup.alice_ticket.id)]
    assert d["notes"][0]["body"].startswith("Watch")
    assert len(d["unassigned"]) == 2


def test_auto_assign_prefers_skill_then_least_loaded(setup, agent):
    bob = make_user("second@team.test")
    from plane.db.models import ProjectMember, WorkspaceMember

    WorkspaceMember.objects.create(workspace=setup.ws, member=bob, role=15)
    ProjectMember.objects.create(project=setup.project, member=bob, role=15, workspace=setup.ws)
    c = client_for(agent)
    c.patch(f"{BASE}/availability/", {"status": "available"}, format="json")
    client_for(bob).patch(f"{BASE}/availability/", {"status": "available", "skills": ["Billing"]}, format="json")
    assert c.patch(f"{BASE}/desks/{setup.desk.id}/auto-assign/", {"is_enabled": True}, format="json").json()["is_enabled"]
    # with nobody holding tickets, the tie goes to the lower id; once agent is busy bob gets it
    c.patch(f"{BASE}/availability/", {"status": "busy"}, format="json")
    t = create_ticket(desk=setup.desk, name="New", description_html="<p>x</p>", contact=setup.alice, channel=TicketChannel.PORTAL)
    assert list(IssueAssignee.objects.filter(issue=t.issue).values_list("assignee_id", flat=True)) == [bob.id]
    # offline agents are never picked
    client_for(bob).patch(f"{BASE}/availability/", {"status": "offline"}, format="json")
    t2 = create_ticket(desk=setup.desk, name="New2", description_html="<p>x</p>", contact=setup.alice, channel=TicketChannel.PORTAL)
    assert not IssueAssignee.objects.filter(issue=t2.issue).exists()
    assert client_for(bob).patch(f"{BASE}/availability/", {"status": "nonsense"}, format="json").status_code == 400


def test_major_incident_update_reaches_linked_tickets(setup, agent):
    c = client_for(agent)
    inc = c.post(f"{BASE}/incidents/", {"desk": str(setup.desk.id), "title": "SMS outage",
                 "tickets": [str(setup.alice_ticket.id), str(setup.gina_ticket.id)]}, format="json").json()
    assert inc["ticket_count"] == 2
    # a closed ticket is left alone
    Issue.objects.filter(pk=setup.gina_ticket.issue_id).update(state=setup.done)
    r = c.post(f"{BASE}/incidents/{inc['id']}/updates/", {"body": "Carrier is rerouting traffic"}, format="json")
    assert r.status_code == 201 and r.json()["ticket_count"] == 1
    public = IssueComment.objects.filter(issue=setup.alice_ticket.issue, access="EXTERNAL")
    assert public.count() == 1 and "rerouting" in public.first().comment_html
    assert not IssueComment.objects.filter(issue=setup.gina_ticket.issue, access="EXTERNAL").exists()
    assert c.get(f"{BASE}/incidents/{inc['id']}/").json()["updates"][0]["ticket_count"] == 1


def test_csat_survey_flow(setup):
    t = started(setup.alice_ticket, FRIDAY_4PM)
    resolved = FRIDAY_4PM + timedelta(hours=1)
    survey = send_survey_if_resolved(t, resolved)
    assert survey and len(mail.outbox) == 1 and survey.token in mail.outbox[0].body
    assert send_survey_if_resolved(t, resolved - timedelta(days=1)) is None  # same resolution, no second mail
    from rest_framework.test import APIClient

    anon = APIClient()
    url = f"/api/support/csat/{survey.token}/"
    assert anon.get(url).status_code == 200
    assert anon.post(url, {"rating": "9"}).status_code == 400
    assert anon.post(url, {"rating": "5", "comment": "great"}).status_code == 200
    assert anon.get("/api/support/csat/bogus/").status_code == 404
    survey.refresh_from_db()
    assert survey.rating == 5
    from plane.support.tests.conftest import client_for as cf

    agent = setup.ws.owner
    summary = cf(agent).get(f"{BASE}/csat/").json()
    assert summary["responses"] == 1 and summary["average"] == 5.0


def test_bots_and_former_users_are_not_support_agents(setup, agent):
    # imported Jira accounts like "Automation for Jira" (a bot) and "Former user" (deleted account) must never be
    # listed as agents or receive auto-assigned tickets
    from plane.db.models import ProjectMember, WorkspaceMember
    from plane.support.models import AgentAvailability

    bot = make_user("automation@jira-import.invalid")
    bot.is_bot = True
    bot.display_name = "Automation for Jira"
    bot.save()
    former = make_user("former@jira-import.invalid")
    former.display_name = "Former user"
    former.save()
    for u in (bot, former):
        WorkspaceMember.objects.create(workspace=setup.ws, member=u, role=15)
        ProjectMember.objects.create(project=setup.project, member=u, role=15, workspace=setup.ws)
        AgentAvailability.objects.create(workspace=setup.ws, user=u, status="available")
    listed = {r["user"] if isinstance(r["user"], str) else r["user"]["id"] for r in client_for(agent).get(f"{BASE}/availability/").json()}
    assert str(bot.id) not in listed and str(former.id) not in listed
    client_for(agent).patch(f"{BASE}/desks/{setup.desk.id}/auto-assign/", {"is_enabled": True}, format="json")
    t = create_ticket(desk=setup.desk, name="New", description_html="<p>x</p>", contact=setup.alice, channel=TicketChannel.PORTAL)
    assert not IssueAssignee.objects.filter(issue=t.issue, assignee__in=[bot, former]).exists()
