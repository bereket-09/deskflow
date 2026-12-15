# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Customer region routing and L2 / L3 escalation of unanswered P1 tickets and SLA breaches."""

from datetime import datetime, time, timedelta, timezone as tz

import pytest

from plane.db.models import IssueAssignee, Notification, ProjectMember, WorkspaceMember
from plane.support.models import OnCallShift, Region, RegionMembership, TicketEscalation, TicketSLA
from plane.support.services.escalation import escalate_due
from plane.support.services.tickets import create_ticket
from plane.support.models import TicketChannel
from plane.support.tests.conftest import client_for, make_user

pytestmark = pytest.mark.django_db
BASE = "/api/support/workspaces/team"


def add_agent(setup, email, available=True):
    u = make_user(email)
    WorkspaceMember.objects.create(workspace=setup.ws, member=u, role=15)
    ProjectMember.objects.create(project=setup.project, member=u, role=15, workspace=setup.ws)
    if available:
        from plane.support.models import AgentAvailability

        AgentAvailability.objects.create(workspace=setup.ws, user=u, status="available")
    return u


def region(setup, code):
    return Region.objects.create(workspace=setup.ws, code=code, time_zone="UTC", shift_start=time(0, 0), shift_end=time(0, 0))


def member(reg, user, level):
    return RegionMembership.objects.create(region=reg, user=user, level=level)


def on_call(reg, user):
    now = datetime.now(tz.utc)
    return OnCallShift.objects.create(region=reg, user=user, starts_at=now - timedelta(hours=1), ends_at=now + timedelta(hours=1))


def assignees(ticket):
    return set(IssueAssignee.objects.filter(issue=ticket.issue).values_list("assignee_id", flat=True))


# ---------------------------------------------------------------- customer region routing


def test_customer_region_is_set_and_validated_through_the_api(setup, agent):
    emea = region(setup, "EMEA")
    c = client_for(agent)
    r = c.patch(f"{BASE}/customers/{setup.acme.id}/", {"region": str(emea.id)}, format="json")
    assert r.status_code == 200 and r.json()["region"] == str(emea.id)
    from plane.db.models import Workspace

    other_ws = Workspace.objects.create(name="Other", owner=agent, slug="other")
    foreign = Region.objects.create(workspace=other_ws, code="X")
    assert c.patch(f"{BASE}/customers/{setup.acme.id}/", {"region": str(foreign.id)}, format="json").status_code == 400


def test_new_ticket_goes_to_the_customer_regions_on_call_agent(setup, agent):
    client_for(agent).patch(f"{BASE}/desks/{setup.desk.id}/auto-assign/", {"is_enabled": True}, format="json")
    emea, apac = region(setup, "EMEA"), region(setup, "APAC")
    eu = add_agent(setup, "eu@team.test")
    ap = add_agent(setup, "ap@team.test")
    member(emea, eu, "l1")
    member(apac, ap, "l1")
    on_call(emea, eu)
    on_call(apac, ap)
    setup.acme.region = emea
    setup.acme.save()
    # ap has no tickets and eu has some, so plain load balancing would choose ap
    for i in range(2):
        t = create_ticket(desk=setup.desk, name=f"x{i}", description_html="<p>x</p>", contact=setup.gina, channel=TicketChannel.PORTAL)
        IssueAssignee.objects.filter(issue=t.issue).delete()
        IssueAssignee.objects.create(issue=t.issue, assignee=eu, project_id=setup.project.id, workspace_id=setup.ws.id)
    t = create_ticket(desk=setup.desk, name="A", description_html="<p>x</p>", contact=setup.alice, channel=TicketChannel.PORTAL)
    assert assignees(t) == {eu.id}


def test_no_region_or_nobody_on_call_falls_back_to_the_normal_logic(setup, agent):
    client_for(agent).patch(f"{BASE}/desks/{setup.desk.id}/auto-assign/", {"is_enabled": True}, format="json")
    emea = region(setup, "EMEA")
    eu = add_agent(setup, "eu@team.test")
    member(emea, eu, "l1")  # on shift (always-open window) but no on-call slot
    setup.acme.region = emea
    setup.acme.save()
    t = create_ticket(desk=setup.desk, name="A", description_html="<p>x</p>", contact=setup.alice, channel=TicketChannel.PORTAL)
    assert assignees(t) == {eu.id}
    t2 = create_ticket(desk=setup.desk, name="B", description_html="<p>x</p>", contact=setup.gina, channel=TicketChannel.PORTAL)
    assert assignees(t2) == {eu.id}


# ---------------------------------------------------------------- escalation


def p1_ticket(setup, contact=None, priority="urgent", minutes_old=60):
    t = create_ticket(
        desk=setup.desk, name="P1 down", description_html="<p>x</p>", contact=contact or setup.alice,
        channel=TicketChannel.PORTAL, priority=priority,
    )
    now = datetime.now(tz.utc)
    TicketSLA.objects.update_or_create(
        ticket=t,
        defaults={"first_response_target": 15, "first_response_due_at": now - timedelta(minutes=minutes_old - 15)},
    )
    return t


@pytest.fixture
def tiers(setup):
    emea, apac = region(setup, "EMEA"), region(setup, "APAC")
    l2_eu, l2_ap = add_agent(setup, "l2eu@team.test"), add_agent(setup, "l2ap@team.test")
    l3 = add_agent(setup, "l3@team.test")
    member(emea, l2_eu, "l2")
    member(apac, l2_ap, "l2")
    member(apac, l3, "l3")
    on_call(apac, l2_ap)
    on_call(emea, l2_eu)
    class T: pass
    t = T()
    t.emea, t.apac, t.l2_eu, t.l2_ap, t.l3 = emea, apac, l2_eu, l2_ap, l3
    return t


def test_unacknowledged_p1_goes_to_l2_of_the_customers_region_then_l3(setup, tiers):
    setup.acme.region = tiers.emea
    setup.acme.save()
    t = p1_ticket(setup)
    assert escalate_due() == 1
    t.refresh_from_db()
    assert t.escalation_level == "l2"
    assert tiers.l2_eu.id in assignees(t) and tiers.l2_ap.id not in assignees(t)
    row = TicketEscalation.objects.get(ticket=t)
    assert (row.from_level, row.to_level, row.escalated_by_id) == ("l1", "l2", None)
    note = Notification.objects.get(receiver=tiers.l2_eu, entity_identifier=t.issue_id)
    assert "escalated L1 to L2" in note.title
    assert escalate_due() == 0  # not again right away
    # one more window with nobody answering -> L3
    TicketEscalation.objects.filter(ticket=t).update(created_at=datetime.now(tz.utc) - timedelta(minutes=20))
    assert escalate_due() == 1
    t.refresh_from_db()
    assert t.escalation_level == "l3" and tiers.l3.id in assignees(t)
    assert escalate_due() == 0


def test_acknowledged_or_low_priority_tickets_are_not_escalated(setup, tiers):
    acked = p1_ticket(setup)
    acked.first_response_at = datetime.now(tz.utc)
    acked.save()
    medium = p1_ticket(setup, priority="medium")
    fresh = p1_ticket(setup, minutes_old=5)  # window (15 min) still open
    assert escalate_due() == 0
    for t in (acked, medium, fresh):
        t.refresh_from_db()
        assert t.escalation_level == "l1"


def test_sla_breach_on_any_priority_goes_to_l2_once(setup, tiers):
    t = p1_ticket(setup, priority="medium")
    TicketSLA.objects.filter(ticket=t).update(resolution_breached_at=datetime.now(tz.utc))
    assert escalate_due() == 1
    t.refresh_from_db()
    assert t.escalation_level == "l2"
    TicketEscalation.objects.filter(ticket=t).update(created_at=datetime.now(tz.utc) - timedelta(hours=5))
    assert escalate_due() == 0  # a non-P1 does not climb to L3 automatically


def test_p1_without_any_l2_goes_straight_to_l3_and_nobody_is_emailed(setup, tiers, mailoutbox):
    RegionMembership.objects.filter(level="l2").delete()
    t = p1_ticket(setup)
    assert escalate_due() == 1
    t.refresh_from_db()
    assert t.escalation_level == "l3"
    assert not any(m.to for m in mailoutbox)


def test_task_is_registered_on_the_beat_schedule():
    from plane.celery import app

    assert app.conf.beat_schedule["support-escalate-unacknowledged"]["task"] == "plane.support.tasks.escalate_unacknowledged"


# ---------------------------------------------------------------- portal as a workspace guest


def test_guest_account_uses_the_portal_end_to_end_and_sees_no_internal_projects(setup):
    guest = make_user("guest@acme.test")
    WorkspaceMember.objects.create(workspace=setup.ws, member=guest, role=5)
    contact = setup.alice
    contact.user = guest
    contact.save()
    c = client_for(guest)
    me = c.get("/api/support/portal/me/").json()
    assert [m["contact_id"] for m in me] == [str(contact.id)]
    p = f"/api/support/portal/{contact.id}"
    desk = c.get(f"{p}/desks/").json()[0]["id"]
    made = c.post(f"{p}/tickets/", {"desk": desk, "title": "Cannot log in", "description_html": "<p>help</p>"}, format="json")
    assert made.status_code == 201
    tid = made.json()["id"]
    assert c.post(f"{p}/tickets/{tid}/comments/", {"body_html": "<p>any news?</p>"}, format="json").status_code == 201
    keys = {t["key"] for t in c.get(f"{p}/tickets/").json()["results"]}
    assert made.json()["key"] in keys and setup.gina_ticket.issue.name not in str(c.get(f"{p}/tickets/").json())
    assert c.get(f"{p}/tickets/{tid}/").json()["status"]
    # the guest sees the Acme tickets only, and no internal project
    assert c.get("/api/workspaces/team/projects/").json() == []
    assert c.get(f"/api/workspaces/team/projects/{setup.project.id}/").status_code != 200


def test_customer_lands_on_the_portal_after_sign_in_and_staff_do_not(setup, agent):
    from plane.authentication.utils.redirection_path import get_redirection_path
    from plane.db.models import Profile

    guest = make_user("lander@acme.test")
    Profile.objects.update_or_create(user=guest, defaults={"is_onboarded": True})
    WorkspaceMember.objects.create(workspace=setup.ws, member=guest, role=5)
    setup.alice.user = guest
    setup.alice.save()
    assert get_redirection_path(guest) == "portal"
    # the same person as a member is staff: they go to the workspace
    WorkspaceMember.objects.filter(member=guest).update(role=15)
    assert get_redirection_path(guest) == setup.ws.slug
