# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from datetime import date, datetime, time, timedelta, timezone as tz

import pytest
from django.core import mail

from plane.db.models import Issue, IssueActivity, Notification
from plane.support.models import (
    SLACalendar,
    SLAHoliday,
    SLAPolicy,
    SLATarget,
    SupportTicket,
)
from plane.support.services.sla import refresh_sla
from plane.support.services.sla_alerts import send_sla_alert
from plane.support.tests.conftest import client_for

pytestmark = pytest.mark.django_db

FRIDAY_4PM = datetime(2026, 12, 4, 16, 0, tzinfo=tz.utc)  # 2026-12-04 is a Friday


def utc(*args):
    return datetime(*args, tzinfo=tz.utc)


def business_calendar(s, **kw):
    return SLACalendar.objects.create(
        workspace=s.ws, name="Office", time_zone="UTC", business_days=[0, 1, 2, 3, 4],
        start_time=time(9), end_time=time(17), **kw,
    )


def policy(s, calendar, fr=120, res=480, priority="medium", **kw):
    p = SLAPolicy.objects.create(workspace=s.ws, name="P", calendar=calendar, **kw)
    SLATarget.objects.create(policy=p, priority=priority, tier="", first_response_minutes=fr, resolution_minutes=res)
    return p


def started(ticket, when):
    Issue.objects.filter(pk=ticket.issue_id).update(created_at=when, priority="medium")
    ticket.refresh_from_db()
    ticket.issue.refresh_from_db()
    return ticket


def state_change(ticket, when, old, new):
    a = IssueActivity.objects.create(
        issue=ticket.issue, project=ticket.issue.project, workspace=ticket.workspace,
        verb="updated", field="state", old_identifier=old.id, new_identifier=new.id,
    )
    IssueActivity.objects.filter(pk=a.pk).update(created_at=when)
    Issue.objects.filter(pk=ticket.issue_id).update(state=new)


def test_no_policy_means_no_clock(setup):
    sla = refresh_sla(setup.alice_ticket)
    assert sla.first_response_due_at is None and sla.policy_id is None


def test_business_hours_skip_the_weekend(setup):
    p = policy(setup, business_calendar(setup))
    t = started(setup.alice_ticket, FRIDAY_4PM)
    sla = refresh_sla(t, now=FRIDAY_4PM + timedelta(minutes=5))
    # 60 minutes left on Friday, 60 more on Monday morning
    assert sla.first_response_due_at == utc(2026, 12, 7, 10, 0)
    assert sla.policy_id == p.id


def test_24x7_runs_through_the_weekend(setup):
    cal = SLACalendar.objects.create(workspace=setup.ws, name="24/7", is_24x7=True)
    policy(setup, cal)
    t = started(setup.alice_ticket, FRIDAY_4PM)
    assert refresh_sla(t, now=FRIDAY_4PM).first_response_due_at == FRIDAY_4PM + timedelta(minutes=120)


def test_holiday_is_skipped(setup):
    cal = business_calendar(setup)
    SLAHoliday.objects.create(calendar=cal, date=date(2026, 12, 7), name="Closed")
    policy(setup, cal)
    t = started(setup.alice_ticket, FRIDAY_4PM)
    assert refresh_sla(t, now=FRIDAY_4PM).first_response_due_at == utc(2026, 12, 8, 10, 0)


def test_time_zone_moves_the_working_day(setup):
    cal = SLACalendar.objects.create(
        workspace=setup.ws, name="Berlin", time_zone="Europe/Berlin", business_days=[0, 1, 2, 3, 4],
        start_time=time(9), end_time=time(17),
    )
    policy(setup, cal, fr=60)
    t = started(setup.alice_ticket, utc(2026, 12, 7, 0, 0))  # Monday, midnight UTC = 01:00 Berlin
    # opens 09:00 Berlin = 08:00 UTC, so the 60 minutes end at 09:00 UTC
    assert refresh_sla(t, now=utc(2026, 12, 7, 0, 0)).first_response_due_at == utc(2026, 12, 7, 9, 0)


def test_waiting_on_customer_pauses_the_clock(setup):
    cal = SLACalendar.objects.create(workspace=setup.ws, name="24/7", is_24x7=True)
    policy(setup, cal, fr=120, res=240)
    t = started(setup.alice_ticket, FRIDAY_4PM)
    state_change(t, FRIDAY_4PM + timedelta(minutes=30), setup.open_state, setup.waiting)
    state_change(t, FRIDAY_4PM + timedelta(minutes=90), setup.waiting, setup.open_state)
    sla = refresh_sla(t, now=FRIDAY_4PM + timedelta(minutes=100))
    # 60 minutes of pause push the 120 minute target from 18:00 to 19:00
    assert sla.first_response_due_at == FRIDAY_4PM + timedelta(minutes=180)
    assert sla.first_response_minutes_used == 40
    assert not sla.is_paused


def test_clock_is_paused_while_waiting(setup):
    cal = SLACalendar.objects.create(workspace=setup.ws, name="24/7", is_24x7=True)
    policy(setup, cal, fr=120, res=240)
    t = started(setup.alice_ticket, FRIDAY_4PM)
    state_change(t, FRIDAY_4PM + timedelta(minutes=30), setup.open_state, setup.waiting)
    sla = refresh_sla(t, now=FRIDAY_4PM + timedelta(hours=10))
    assert sla.is_paused
    assert sla.first_response_breached_at is None  # ten hours of waiting do not count
    assert sla.first_response_minutes_used == 30


def test_breach_and_first_response_met(setup):
    cal = SLACalendar.objects.create(workspace=setup.ws, name="24/7", is_24x7=True)
    policy(setup, cal, fr=60, res=240)
    t = started(setup.alice_ticket, FRIDAY_4PM)
    late = refresh_sla(t, now=FRIDAY_4PM + timedelta(minutes=61))
    assert late.first_response_breached_at == FRIDAY_4PM + timedelta(minutes=60)
    assert ("first_response", "breach") in late.alerts
    SupportTicket.objects.filter(pk=t.pk).update(first_response_at=FRIDAY_4PM + timedelta(minutes=30))
    t.refresh_from_db()
    ok = refresh_sla(t, now=FRIDAY_4PM + timedelta(minutes=300))
    assert ok.first_response_breached_at is None
    assert ok.first_response_minutes_used == 30
    assert ("first_response", "breach") not in ok.alerts


def test_warning_comes_before_breach_and_reopen_is_counted(setup):
    cal = SLACalendar.objects.create(workspace=setup.ws, name="24/7", is_24x7=True)
    policy(setup, cal, fr=100, res=1000, warn_at_percent=80)
    t = started(setup.alice_ticket, FRIDAY_4PM)
    sla = refresh_sla(t, now=FRIDAY_4PM + timedelta(minutes=85))
    assert sla.alerts == [("first_response", "warn")]
    state_change(t, FRIDAY_4PM + timedelta(minutes=10), setup.open_state, setup.done)
    state_change(t, FRIDAY_4PM + timedelta(minutes=20), setup.done, setup.open_state)
    assert refresh_sla(t, now=FRIDAY_4PM + timedelta(minutes=30)).reopen_count == 1


def test_resolution_stops_at_done(setup):
    cal = SLACalendar.objects.create(workspace=setup.ws, name="24/7", is_24x7=True)
    policy(setup, cal, fr=30, res=60)
    t = started(setup.alice_ticket, FRIDAY_4PM)
    state_change(t, FRIDAY_4PM + timedelta(minutes=45), setup.open_state, setup.done)
    sla = refresh_sla(t, now=FRIDAY_4PM + timedelta(days=3))
    assert sla.resolved_at == FRIDAY_4PM + timedelta(minutes=45)
    assert sla.resolution_breached_at is None and sla.resolution_minutes_used == 45
    assert sla.first_response_breached_at is not None  # closed without ever replying, after 30 minutes


def test_tier_target_beats_default(setup):
    cal = SLACalendar.objects.create(workspace=setup.ws, name="24/7", is_24x7=True)
    p = policy(setup, cal, fr=120)
    setup.acme.sla_tier = "premium"
    setup.acme.save()
    SLATarget.objects.create(policy=p, priority="medium", tier="premium", first_response_minutes=15, resolution_minutes=60)
    t = started(setup.alice_ticket, FRIDAY_4PM)
    assert refresh_sla(t, now=FRIDAY_4PM).first_response_due_at == FRIDAY_4PM + timedelta(minutes=15)
    g = started(setup.gina_ticket, FRIDAY_4PM)  # standard tier falls back to the default row
    assert refresh_sla(g, now=FRIDAY_4PM).first_response_due_at == FRIDAY_4PM + timedelta(minutes=120)


def test_alert_creates_in_app_email_and_marks_sent(setup, agent):
    from plane.db.models import IssueAssignee

    IssueAssignee.objects.create(issue=setup.alice_ticket.issue, assignee=agent, project=setup.project, workspace=setup.ws)
    cal = SLACalendar.objects.create(workspace=setup.ws, name="24/7", is_24x7=True)
    policy(setup, cal, fr=1, res=2)
    t = started(setup.alice_ticket, FRIDAY_4PM)
    sla = refresh_sla(t, now=FRIDAY_4PM + timedelta(minutes=5))
    send_sla_alert(t, "first_response", "breach")
    assert Notification.objects.filter(receiver=agent, sender="in_app:issue_activities:sla").count() == 1
    assert len(mail.outbox) == 1 and "breached" in mail.outbox[0].subject
    sla.refresh_from_db()
    assert sla.first_response_alerted_at is not None


# ---------------------------------------------------------------- API


def test_queues_breached_and_about_to_breach(setup, agent):
    cal = SLACalendar.objects.create(workspace=setup.ws, name="24/7", is_24x7=True)
    policy(setup, cal, fr=100, res=1000)
    now = datetime.now(tz.utc)
    a = started(setup.alice_ticket, now - timedelta(minutes=90))
    g = started(setup.gina_ticket, now - timedelta(minutes=200))
    refresh_sla(a)
    refresh_sla(g)
    c = client_for(agent)
    soon = c.get(f"/api/support/workspaces/team/desks/{setup.desk.id}/queues/breach_soon/").json()
    assert [r["id"] for r in soon["results"]] == [str(a.id)]
    breached = c.get(f"/api/support/workspaces/team/desks/{setup.desk.id}/queues/breached/").json()
    assert [r["id"] for r in breached["results"]] == [str(g.id)]
    assert breached["counts"]["breached"] == 1 and breached["counts"]["breach_soon"] == 1
    assert breached["results"][0]["sla"]["first_response"]["status"] == "breached"


def test_escalation_walks_levels_and_links_a_dev_item(setup, agent):
    from plane.db.models import Project, ProjectMember, State

    dev = Project.objects.create(name="Dev", identifier="DEV", workspace=setup.ws)
    ProjectMember.objects.create(project=dev, member=agent, role=20, workspace=setup.ws)
    State.objects.create(name="Todo", group="unstarted", project=dev, workspace=setup.ws, default=True)
    c = client_for(agent)
    url = f"/api/support/workspaces/team/tickets/{setup.alice_ticket.id}/escalate/"
    assert c.post(url, {"level": "l2"}, format="json").status_code == 400  # needs a reason
    r = c.post(url, {"level": "l2", "reason": "Needs network team"}, format="json")
    assert r.status_code == 201 and r.json()["level"] == "l2"
    r = c.post(url, {"level": "engineering", "reason": "Bug in SMS gateway", "dev_project": str(dev.id)}, format="json")
    assert r.status_code == 201
    assert r.json()["escalation"]["dev_issue_key"].startswith("DEV-")
    hist = c.get(url).json()
    assert hist["level"] == "engineering"
    assert [(h["from_level"], h["to_level"]) for h in hist["history"]] == [("l1", "l2"), ("l2", "engineering")]
    setup.alice_ticket.refresh_from_db()
    assert setup.alice_ticket.escalation_level == "engineering"
    assert c.post(url, {"level": "bogus"}, format="json").status_code == 400


def test_policy_api_validates_and_saves_targets(setup, agent):
    c = client_for(agent)
    base = "/api/support/workspaces/team/sla"
    cal = c.post(f"{base}/calendars/", {"name": "Office", "time_zone": "Europe/Berlin", "business_days": [0, 1, 2, 3, 4],
                                       "holidays": [{"date": "2026-12-25", "name": "Christmas"}]}, format="json")
    assert cal.status_code == 201 and cal.json()["holidays"][0]["name"] == "Christmas"
    assert c.post(f"{base}/calendars/", {"name": "X", "time_zone": "Mars/Base"}, format="json").status_code == 400
    bad = c.post(f"{base}/policies/", {"name": "P", "calendar": cal.json()["id"],
                 "targets": [{"priority": "urgent", "first_response_minutes": 60, "resolution_minutes": 30}]}, format="json")
    assert bad.status_code == 400
    ok = c.post(f"{base}/policies/", {"name": "P", "calendar": cal.json()["id"],
                "targets": [{"priority": "urgent", "first_response_minutes": 15, "resolution_minutes": 240}]}, format="json")
    assert ok.status_code == 201 and ok.json()["targets"][0]["priority"] == "urgent"
    d = c.post(f"{base}/defaults/", {}, format="json")
    assert d.status_code == 201 and len(d.json()["targets"]) == 12
