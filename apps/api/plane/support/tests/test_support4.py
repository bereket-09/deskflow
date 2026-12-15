# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Undo merge, cc'd contacts in "My requests", and the resolved time of major incidents."""

import pytest

from plane.db.models import (
    FileAsset,
    IssueActivity,
    IssueComment,
    IssueRelation,
    IssueSubscriber,
    ProjectMember,
    WorkspaceMember,
)
from plane.support.models import MajorIncident, SupportTicket, TicketChannel, TicketContact
from plane.support.services.tickets import create_ticket

from .conftest import client_for, make_user

pytestmark = pytest.mark.django_db


def url(setup, ticket, suffix):
    return f"/api/support/workspaces/{setup.ws.slug}/tickets/{ticket.id}/{suffix}"


@pytest.fixture
def pair(setup):
    original = create_ticket(
        desk=setup.desk, name="Acme: SMS delayed", description_html="<p>z</p>", contact=setup.bob, channel=TicketChannel.PORTAL
    )
    return setup.alice_ticket, original


@pytest.fixture
def member(setup):
    user = make_user("member@team.test")
    WorkspaceMember.objects.create(workspace=setup.ws, member=user, role=15)
    ProjectMember.objects.create(project=setup.project, member=user, role=15, workspace=setup.ws)
    return user


@pytest.fixture
def merged(setup, agent, member, pair):
    dup, original = pair
    comment = IssueComment.objects.create(
        issue=dup.issue, project=setup.project, workspace=setup.ws, comment_html="<p>from alice</p>",
        actor=agent, access="EXTERNAL",
    )
    own = IssueComment.objects.create(
        issue=original.issue, project=setup.project, workspace=setup.ws, comment_html="<p>bob's</p>", actor=agent
    )
    asset = FileAsset.objects.create(
        attributes={"name": "log.txt"}, asset="k/log.txt", size=3, workspace=setup.ws, project=setup.project,
        issue=dup.issue, entity_type=FileAsset.EntityTypeContext.ISSUE_ATTACHMENT, is_uploaded=True,
    )
    IssueSubscriber.objects.create(issue=dup.issue, subscriber=member, project=setup.project, workspace=setup.ws)
    old_state = dup.issue.state
    r = client_for(agent).post(url(setup, dup, "merge/"), {"into": str(original.id)}, format="json")
    assert r.status_code == 200, r.content
    return dup, original, comment, own, asset, old_state


class TestUnmerge:
    def test_undo_moves_everything_back(self, setup, agent, member, merged):
        dup, original, comment, own, asset, old_state = merged
        r = client_for(member).post(url(setup, dup, "unmerge/"), format="json")
        assert r.status_code == 200, r.content
        assert r.json()["unmerge"]["comments"] == 1

        for obj in (dup, dup.issue, comment, own, asset):
            obj.refresh_from_db()
        assert dup.merged_into_id is None
        assert dup.issue.state_id == old_state.id
        assert comment.issue_id == dup.issue_id and own.issue_id == original.issue_id
        assert asset.issue_id == dup.issue_id
        assert not IssueSubscriber.objects.filter(issue=original.issue, subscriber=member).exists()
        assert not TicketContact.objects.filter(ticket=original, contact=setup.alice).exists()
        assert not IssueRelation.objects.filter(issue=dup.issue, related_issue=original.issue).exists()
        # public note on both, history on both
        for t in (dup, original):
            assert IssueComment.objects.filter(issue=t.issue, external_source="support_merge", comment_html__contains="undone").exists()
            assert IssueActivity.objects.filter(issue=t.issue, field="duplicate", comment__startswith="undid").exists()

    def test_target_closed_needs_admin(self, setup, agent, member, merged):
        dup, original, *_ = merged
        original.issue.state = setup.done
        original.issue.save()
        assert client_for(member).post(url(setup, dup, "unmerge/"), format="json").status_code == 403
        dup.refresh_from_db()
        assert dup.merged_into_id == original.id
        assert client_for(agent).post(url(setup, dup, "unmerge/"), format="json").status_code == 200

    def test_not_merged_and_outsiders(self, setup, agent, pair):
        dup, original = pair
        assert client_for(agent).post(url(setup, dup, "unmerge/"), format="json").status_code == 400
        outsider = make_user("out@else.test")
        assert client_for(outsider).post(url(setup, dup, "unmerge/"), format="json").status_code == 404

    def test_earlier_duplicates_are_repointed_back(self, setup, agent, merged):
        dup, original, *_ = merged
        third = create_ticket(
            desk=setup.desk, name="Third", description_html="<p>t</p>", contact=setup.alice, channel=TicketChannel.PORTAL
        )
        # `third` was merged into dup before dup was merged: simulate by merging it first, then dup again
        client_for(agent).post(url(setup, dup, "unmerge/"), format="json")
        client_for(agent).post(url(setup, third, "merge/"), {"into": str(dup.id)}, format="json")
        client_for(agent).post(url(setup, dup, "merge/"), {"into": str(original.id)}, format="json")
        third.refresh_from_db()
        assert third.merged_into_id == original.id
        client_for(agent).post(url(setup, dup, "unmerge/"), format="json")
        third.refresh_from_db()
        assert third.merged_into_id == dup.id


class TestPortalMine:
    def test_cc_contact_sees_it_under_my_requests(self, setup, pair):
        dup, original = pair
        TicketContact.objects.create(ticket=original, contact=setup.alice, workspace=setup.ws)
        setup.alice.can_view_organisation_tickets = False
        setup.alice.save()
        r = client_for(setup.alice_user).get(f"/api/support/portal/{setup.alice.id}/tickets/?scope=mine")
        ids = {t["id"] for t in r.json()["results"]}
        assert str(original.id) in ids and str(dup.id) in ids
        # bob is not cc'd on alice's own ticket
        r = client_for(setup.bob_user).get(f"/api/support/portal/{setup.bob.id}/tickets/?scope=mine")
        assert str(dup.id) not in {t["id"] for t in r.json()["results"]}


class TestIncidentResolvedAt:
    def test_set_on_resolve_and_cleared_on_reopen(self, setup, agent):
        inc = MajorIncident.objects.create(desk=setup.desk, workspace=setup.ws, title="Outage")
        base = f"/api/support/workspaces/{setup.ws.slug}/incidents/{inc.id}/"
        c = client_for(agent)
        assert c.patch(base, {"is_resolved": True}, format="json").json()["resolved_at"] is not None
        inc.refresh_from_db()
        first = inc.resolved_at
        assert first is not None
        # patching the title does not move it
        c.patch(base, {"title": "Outage 2"}, format="json")
        inc.refresh_from_db()
        assert inc.resolved_at == first
        assert c.patch(base, {"is_resolved": False}, format="json").json()["resolved_at"] is None


# ------------------------------------------------------------------ Customers column, sort and filter in the list


class TestListCustomers:
    @pytest.fixture
    def items(self, setup, pair):
        from plane.db.models import Issue
        from plane.support.models import SupportTicket

        dup, original = pair
        gina_t = setup.gina_ticket
        mk = lambda name: Issue.objects.create(name=name, project=setup.project, workspace=setup.ws)  # noqa: E731
        two, one, zero = mk("Hits two customers"), mk("Hits one"), mk("Hits none")
        rel = lambda a, b: IssueRelation.objects.create(  # noqa: E731
            issue=a, related_issue=b, relation_type="relates_to", project=setup.project, workspace=setup.ws
        )
        rel(two, setup.alice_ticket.issue)  # acme
        rel(gina_t.issue, two)  # globex, other direction
        rel(two, original.issue)  # second acme ticket: same customer, counted once
        rel(one, setup.alice_ticket.issue)
        return {"two": two, "one": one, "zero": zero, "ticket": setup.alice_ticket}

    def test_filter_and_order(self, setup, items):
        from plane.db.models import Issue
        from plane.utils.filters.filterset import IssueFilterSet
        from plane.utils.order_queryset import order_issue_queryset

        names = lambda **d: set(  # noqa: E731
            IssueFilterSet(data=d, queryset=Issue.issue_objects.all()).qs.values_list("name", flat=True)
        )
        assert names(affects_customers__in="1") == {"Hits two customers", "Hits one"}
        assert names(affects_customers__in="2") == {"Hits two customers"}
        assert names(affects_customers__in="3") == set()
        qs, key = order_issue_queryset(Issue.issue_objects.filter(project=setup.project, name__startswith="Hits"), "-customer_count")
        assert key == "-customer_count"
        assert [i.name for i in qs] == ["Hits two customers", "Hits one", "Hits none"]
        asc, _ = order_issue_queryset(Issue.issue_objects.filter(project=setup.project, name__startswith="Hits"), "customer_count")
        assert [i.name for i in asc][0] == "Hits none"

    def test_matches_the_impact_numbers_and_ignores_tickets(self, setup, items, agent):
        from plane.db.models import Issue
        from plane.support.services.impact import customer_count_expression, linked_tickets, summarise

        rows = Issue.issue_objects.annotate(c=customer_count_expression()).values_list("pk", "c")
        counts = dict(rows)
        for issue in (items["two"], items["one"], items["zero"]):
            expected = summarise(linked_tickets(setup.ws, [issue.id]).get(issue.id, []))["customer_count"]
            assert counts[issue.id] == expected
        assert counts[items["ticket"].issue_id] == 0  # a ticket is not an item with impact

    def test_merged_tickets_count_through_their_target(self, setup, agent, items, pair):
        dup, original = pair
        client_for(agent).post(url(setup, setup.gina_ticket, "merge/"), {"into": str(original.id)}, format="json")
        from plane.db.models import Issue
        from plane.support.services.impact import customer_count_expression

        # `two` is linked to `original`; gina's ticket was merged into it, so globex is still one customer of two
        n = Issue.issue_objects.annotate(c=customer_count_expression()).get(pk=items["two"].pk).c
        assert n == 2

    def test_counts_endpoint_one_query_and_scoped(self, setup, agent, items, django_assert_max_num_queries):
        ids = ",".join(str(i.id) for i in (items["two"], items["one"], items["zero"]))
        c = client_for(agent)
        base = f"/api/support/workspaces/{setup.ws.slug}/customer-impact/counts/"
        with django_assert_max_num_queries(12):
            r = c.get(base, {"ids": ids})
        assert r.json() == {str(items["two"].id): 2, str(items["one"].id): 1}
        outsider = make_user("out@else.test")
        assert client_for(outsider).get(base, {"ids": ids}).status_code == 404
