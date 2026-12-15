# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Merging duplicate tickets and the customer impact of internal work items."""

import pytest

from plane.db.models import (
    FileAsset,
    Issue,
    IssueActivity,
    IssueComment,
    IssueRelation,
    IssueSubscriber,
    Project,
    ProjectMember,
    State,
    Workspace,
    WorkspaceMember,
)
from plane.support.models import MajorIncident, SupportTicket, TicketContact, TicketChannel
from plane.support.services.access import tickets_visible_to
from plane.support.services.tickets import create_ticket

from .conftest import client_for, make_user

pytestmark = pytest.mark.django_db


def url(setup, ticket, suffix="merge/"):
    return f"/api/support/workspaces/{setup.ws.slug}/tickets/{ticket.id}/{suffix}"


@pytest.fixture
def pair(setup, agent):
    """Two Acme tickets: a duplicate (alice) and the original (bob)."""
    dup = setup.alice_ticket
    original = create_ticket(
        desk=setup.desk, name="Acme: SMS delayed", description_html="<p>z</p>", contact=setup.bob, channel=TicketChannel.PORTAL
    )
    return dup, original


@pytest.fixture
def member(setup):
    user = make_user("member@team.test")
    WorkspaceMember.objects.create(workspace=setup.ws, member=user, role=15)
    ProjectMember.objects.create(project=setup.project, member=user, role=15, workspace=setup.ws)
    return user


class TestMerge:
    def test_moves_everything_and_closes_source(self, setup, agent, member, pair):
        dup, original = pair
        c1 = IssueComment.objects.create(
            issue=dup.issue, project=setup.project, workspace=setup.ws, comment_html="<p>from alice</p>",
            actor=agent, access="EXTERNAL", external_source="support_customer",
        )
        c2 = IssueComment.objects.create(
            issue=dup.issue, project=setup.project, workspace=setup.ws, comment_html="<p>internal</p>", actor=agent
        )
        asset = FileAsset.objects.create(
            attributes={"name": "log.txt"}, asset="k/log.txt", size=3, workspace=setup.ws, project=setup.project,
            issue=dup.issue, entity_type=FileAsset.EntityTypeContext.ISSUE_ATTACHMENT, is_uploaded=True,
        )
        IssueSubscriber.objects.create(issue=dup.issue, subscriber=member, project=setup.project, workspace=setup.ws)

        r = client_for(agent).post(url(setup, dup), {"into": str(original.id)}, format="json")
        assert r.status_code == 200, r.content
        assert r.json()["merge"]["comments"] == 2

        c1.refresh_from_db(), c2.refresh_from_db(), asset.refresh_from_db()
        assert c1.issue_id == original.issue_id and c2.issue_id == original.issue_id
        assert asset.issue_id == original.issue_id
        assert IssueSubscriber.objects.filter(issue=original.issue, subscriber=member).exists()
        # alice (reporter of the duplicate) is now a contact on the original
        assert TicketContact.objects.filter(ticket=original, contact=setup.alice).exists()

        dup.refresh_from_db()
        dup.issue.refresh_from_db()
        assert dup.merged_into_id == original.id
        assert dup.issue.state.group == "completed"
        assert dup.issue.completed_at is not None
        rel = IssueRelation.objects.get(issue=dup.issue, related_issue=original.issue)
        assert rel.relation_type == "duplicate"

        # public note on both, from the team
        for t in (dup, original):
            note = IssueComment.objects.filter(issue=t.issue, external_source="support_merge").get()
            assert note.access == "EXTERNAL"
        # history on both tickets
        assert IssueActivity.objects.filter(issue=dup.issue, field="duplicate", new_value__contains="SUP-").exists()
        assert IssueActivity.objects.filter(issue=original.issue, field="duplicate").exists()
        assert IssueActivity.objects.filter(issue=dup.issue, field="state").exists()

    def test_portal_visibility_follows_the_merge(self, setup, agent, pair):
        dup, original = pair
        # bob only sees his own tickets; alice sees the whole organisation. Make alice own-only to prove the point.
        setup.alice.can_view_organisation_tickets = False
        setup.alice.save()
        assert dup in tickets_visible_to(setup.alice)
        assert original not in tickets_visible_to(setup.alice)
        client_for(agent).post(url(setup, dup), {"into": str(original.id)}, format="json")
        visible = list(tickets_visible_to(setup.alice))
        assert original in visible and dup not in visible

    def test_merge_note_is_not_a_first_response(self, setup, agent, pair):
        dup, original = pair
        client_for(agent).post(url(setup, dup), {"into": str(original.id)}, format="json")
        original.refresh_from_db()
        assert original.first_response_at is None

    def test_accepts_a_ticket_key(self, setup, agent, pair):
        dup, original = pair
        key = f"SUP-{original.issue.sequence_id}"
        r = client_for(agent).post(url(setup, dup), {"into": key}, format="json")
        assert r.status_code == 200
        dup.refresh_from_db()
        assert dup.merged_into_id == original.id

    def test_refuses_bad_targets(self, setup, agent, pair):
        dup, original = pair
        c = client_for(agent)
        assert c.post(url(setup, dup), {"into": str(dup.id)}, format="json").status_code == 400
        assert c.post(url(setup, dup), {"into": "SUP-9999"}, format="json").status_code == 404
        assert c.post(url(setup, dup), {"into": "nonsense"}, format="json").status_code == 404
        assert c.post(url(setup, dup), {"into": str(original.id)}, format="json").status_code == 200
        # already merged: neither side can be used again, and no merge loops
        assert c.post(url(setup, dup), {"into": str(original.id)}, format="json").status_code == 400
        assert c.post(url(setup, original), {"into": str(dup.id)}, format="json").status_code == 400

    def test_cross_customer_needs_admin(self, setup, agent, member):
        r = client_for(member).post(
            url(setup, setup.alice_ticket), {"into": str(setup.gina_ticket.id)}, format="json"
        )
        assert r.status_code == 403
        setup.alice_ticket.refresh_from_db()
        assert setup.alice_ticket.merged_into_id is None
        r = client_for(agent).post(
            url(setup, setup.alice_ticket), {"into": str(setup.gina_ticket.id)}, format="json"
        )
        assert r.status_code == 200

    def test_members_only(self, setup, agent, pair):
        dup, original = pair
        outsider = make_user("outsider@team.test")
        assert client_for(outsider).post(url(setup, dup), {"into": str(original.id)}, format="json").status_code == 404
        # workspace member who is not in the project
        ws_only = make_user("wsonly@team.test")
        WorkspaceMember.objects.create(workspace=setup.ws, member=ws_only, role=15)
        r = client_for(ws_only).post(url(setup, dup), {"into": str(original.id)}, format="json")
        assert r.status_code == 403
        # guests cannot write
        guest = make_user("guest@team.test")
        WorkspaceMember.objects.create(workspace=setup.ws, member=guest, role=5)
        assert client_for(guest).post(url(setup, dup), {"into": str(original.id)}, format="json").status_code == 404

    def test_other_workspace_is_invisible(self, setup, agent, pair):
        dup, _ = pair
        other_ws = Workspace.objects.create(name="Other", owner=agent, slug="other")
        WorkspaceMember.objects.create(workspace=other_ws, member=agent, role=20)
        r = client_for(agent).post(
            f"/api/support/workspaces/{other_ws.slug}/tickets/{dup.id}/merge/", {"into": str(dup.id)}, format="json"
        )
        assert r.status_code == 404

    def test_merging_a_merge_target_repoints_earlier_duplicates(self, setup, agent, pair):
        dup, original = pair
        third = create_ticket(
            desk=setup.desk, name="Acme: third", description_html="<p>3</p>", contact=setup.alice, channel=TicketChannel.PORTAL
        )
        c = client_for(agent)
        assert c.post(url(setup, third), {"into": str(dup.id)}, format="json").status_code == 200
        assert c.post(url(setup, dup), {"into": str(original.id)}, format="json").status_code == 200
        third.refresh_from_db()
        assert third.merged_into_id == original.id

    def test_search_for_the_picker(self, setup, agent, pair):
        dup, original = pair
        r = client_for(agent).get(
            f"/api/support/workspaces/{setup.ws.slug}/tickets/search/?q=delayed&exclude={dup.id}"
        )
        assert [t["id"] for t in r.json()] == [str(original.id)]
        client_for(agent).post(url(setup, dup), {"into": str(original.id)}, format="json")
        r = client_for(agent).get(f"/api/support/workspaces/{setup.ws.slug}/tickets/search/?q=SMS")
        assert str(dup.id) not in [t["id"] for t in r.json()]


@pytest.fixture
def internal(setup, agent):
    project = Project.objects.create(name="Platform", identifier="PLAT", workspace=setup.ws)
    ProjectMember.objects.create(project=project, member=agent, role=20, workspace=setup.ws)
    state = State.objects.create(name="Todo", group="unstarted", project=project, workspace=setup.ws, default=True)

    def make(name):
        issue = Issue(name=name, project=project, state=state)
        issue.save()
        return issue

    class I:
        pass

    i = I()
    i.project, i.make = project, make
    i.bug = make("SMS gateway drops messages")
    return i


def relate(setup, issue, ticket, kind="relates_to"):
    IssueRelation.objects.create(
        issue=issue, related_issue=ticket.issue, relation_type=kind, project=issue.project, workspace=setup.ws
    )


class TestCustomerImpact:
    def impact_url(self, setup, issue):
        return f"/api/support/workspaces/{setup.ws.slug}/issues/{issue.id}/customer-impact/"

    def test_counts_customers_and_tickets(self, setup, agent, internal, pair):
        dup, original = pair
        relate(setup, internal.bug, dup)
        relate(setup, internal.bug, original, "blocked_by")
        relate(setup, internal.bug, setup.gina_ticket)
        r = client_for(agent).get(self.impact_url(setup, internal.bug)).json()
        assert (r["customer_count"], r["ticket_count"], r["open_ticket_count"]) == (2, 3, 3)
        assert {c["name"] for c in r["customers"]} == {"Acme", "Globex"}
        assert {t["key"] for t in r["tickets"]} >= {f"SUP-{dup.issue.sequence_id}"}

    def test_closed_tickets_and_reverse_relations(self, setup, agent, internal, pair):
        dup, original = pair
        # relation stored in the other direction counts too
        IssueRelation.objects.create(
            issue=dup.issue, related_issue=internal.bug, relation_type="blocked_by", project=setup.project, workspace=setup.ws
        )
        dup.issue.state = setup.done
        dup.issue.save()
        r = client_for(agent).get(self.impact_url(setup, internal.bug)).json()
        assert (r["customer_count"], r["ticket_count"], r["open_ticket_count"]) == (1, 1, 0)

    def test_tickets_merged_into_a_linked_ticket_count(self, setup, agent, internal, pair):
        dup, original = pair
        relate(setup, internal.bug, original)
        assert client_for(agent).post(url(setup, setup.alice_ticket), {"into": str(original.id)}, format="json").status_code == 200
        r = client_for(agent).get(self.impact_url(setup, internal.bug)).json()
        assert r["ticket_count"] == 2 and r["customer_count"] == 1

    def test_no_links_means_no_impact(self, setup, agent, internal):
        r = client_for(agent).get(self.impact_url(setup, internal.bug)).json()
        assert (r["customer_count"], r["ticket_count"]) == (0, 0)

    def test_a_ticket_has_no_impact_of_its_own(self, setup, agent, internal):
        relate(setup, internal.bug, setup.alice_ticket)
        r = client_for(agent).get(self.impact_url(setup, setup.alice_ticket.issue)).json()
        assert r["is_ticket"] is True and r["ticket_count"] == 0

    def test_hidden_from_non_members(self, setup, agent, internal, member):
        relate(setup, internal.bug, setup.alice_ticket)
        # member is not in PLAT
        assert client_for(member).get(self.impact_url(setup, internal.bug)).status_code == 404
        assert client_for(make_user("x@y.test")).get(self.impact_url(setup, internal.bug)).status_code == 404

    def test_list_sorts_and_filters(self, setup, agent, internal, pair):
        dup, original = pair
        other = internal.make("Billing export slow")
        relate(setup, internal.bug, dup)
        relate(setup, internal.bug, setup.gina_ticket)
        relate(setup, other, original)
        relate(setup, other, dup)
        base = f"/api/support/workspaces/{setup.ws.slug}/customer-impact/"
        rows = client_for(agent).get(base).json()["results"]
        assert [r["name"] for r in rows] == ["SMS gateway drops messages", "Billing export slow"]
        assert rows[0]["customer_count"] == 2
        rows = client_for(agent).get(base + "?order=tickets").json()["results"]
        assert rows[0]["ticket_count"] <= rows[-1]["ticket_count"]
        rows = client_for(agent).get(base + "?min_customers=2").json()["results"]
        assert [r["name"] for r in rows] == ["SMS gateway drops messages"]
        rows = client_for(agent).get(base + f"?project={setup.project.id}").json()["results"]
        assert rows == []  # tickets themselves are not listed

    def test_customer_detail_lists_past_incidents(self, setup, agent):
        inc = MajorIncident.objects.create(desk=setup.desk, workspace=setup.ws, title="SMS outage", is_resolved=True)
        inc.tickets.add(setup.alice_ticket)
        r = client_for(agent).get(f"/api/support/workspaces/{setup.ws.slug}/customers/{setup.acme.id}/").json()
        assert [(i["title"], i["is_resolved"], i["ticket_count"]) for i in r["incidents"]] == [("SMS outage", True, 1)]
        r = client_for(agent).get(f"/api/support/workspaces/{setup.ws.slug}/customers/{setup.globex.id}/").json()
        assert r["incidents"] == []
