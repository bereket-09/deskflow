# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""A client must never see another organisation's tickets, internal notes or internal files."""

import pytest

from plane.db.models import FileAsset, IssueComment

from .conftest import client_for, make_user


def ids(resp):
    return {t["id"] for t in resp.json()["results"]}


@pytest.mark.django_db
class TestPortalIsolation:
    def test_client_sees_only_own_organisation(self, setup):
        r = client_for(setup.alice_user).get(f"/api/support/portal/{setup.alice.id}/tickets/")
        assert r.status_code == 200
        assert ids(r) == {str(setup.alice_ticket.id)}

    def test_other_org_ticket_is_404(self, setup):
        r = client_for(setup.alice_user).get(f"/api/support/portal/{setup.alice.id}/tickets/{setup.gina_ticket.id}/")
        assert r.status_code == 404

    def test_cannot_comment_on_other_org_ticket(self, setup):
        r = client_for(setup.alice_user).post(
            f"/api/support/portal/{setup.alice.id}/tickets/{setup.gina_ticket.id}/comments/",
            {"body_html": "<p>hi</p>"},
            format="json",
        )
        assert r.status_code == 404
        assert not IssueComment.objects.filter(issue=setup.gina_ticket.issue).exists()

    def test_cannot_use_someone_elses_contact_id(self, setup):
        # Alice signed in, but uses Gina's contact id in the URL.
        r = client_for(setup.alice_user).get(f"/api/support/portal/{setup.gina.id}/tickets/")
        assert r.status_code == 404

    def test_contact_without_org_view_sees_only_own(self, setup):
        r = client_for(setup.bob_user).get(f"/api/support/portal/{setup.bob.id}/tickets/")
        assert r.status_code == 200
        assert ids(r) == set()

    def test_deactivated_contact_loses_access(self, setup):
        setup.alice.is_active = False
        setup.alice.save()
        r = client_for(setup.alice_user).get(f"/api/support/portal/{setup.alice.id}/tickets/")
        assert r.status_code == 404

    def test_inactive_customer_falls_back_to_own_tickets(self, setup):
        setup.acme.is_active = False
        setup.acme.save()
        r = client_for(setup.bob_user).get(f"/api/support/portal/{setup.bob.id}/tickets/")
        assert ids(r) == set()

    def test_internal_notes_are_hidden(self, setup, agent):
        issue = setup.alice_ticket.issue
        IssueComment.objects.create(
            issue=issue, project=setup.project, workspace=setup.ws, comment_html="<p>internal: customer is rude</p>",
            actor=agent, access="INTERNAL",
        )
        IssueComment.objects.create(
            issue=issue, project=setup.project, workspace=setup.ws, comment_html="<p>We are on it</p>",
            actor=agent, access="EXTERNAL",
        )
        r = client_for(setup.alice_user).get(f"/api/support/portal/{setup.alice.id}/tickets/{setup.alice_ticket.id}/")
        bodies = [c["body_html"] for c in r.json()["comments"]]
        assert any("We are on it" in b for b in bodies)
        assert not any("internal" in b for b in bodies)

    def test_internal_attachments_are_hidden(self, setup):
        issue = setup.alice_ticket.issue
        FileAsset.objects.create(
            attributes={"name": "internal.pdf"}, asset="k1", workspace=setup.ws, project=setup.project, issue=issue,
            entity_type="ISSUE_ATTACHMENT", is_uploaded=True,
        )
        FileAsset.objects.create(
            attributes={"name": "client.png", "client_visible": True}, asset="k2", workspace=setup.ws,
            project=setup.project, issue=issue, entity_type="ISSUE_ATTACHMENT", is_uploaded=True,
        )
        r = client_for(setup.alice_user).get(f"/api/support/portal/{setup.alice.id}/tickets/{setup.alice_ticket.id}/")
        names = [a["name"] for a in r.json()["attachments"]]
        assert names == ["client.png"]

    def test_client_cannot_use_team_api(self, setup):
        r = client_for(setup.alice_user).get(f"/api/support/workspaces/{setup.ws.slug}/customers/")
        assert r.status_code == 404
        r = client_for(setup.alice_user).get(f"/api/workspaces/{setup.ws.slug}/projects/")
        assert r.status_code in (403, 404)

    def test_portal_response_has_no_internal_fields(self, setup):
        r = client_for(setup.alice_user).get(f"/api/support/portal/{setup.alice.id}/tickets/{setup.alice_ticket.id}/")
        body = r.json()
        for leaked in ("assignee_ids", "state", "customer", "issue", "project", "desk"):
            assert leaked not in body

    def test_anonymous_is_rejected(self, setup):
        from rest_framework.test import APIClient

        r = APIClient().get(f"/api/support/portal/{setup.alice.id}/tickets/")
        assert r.status_code in (401, 403)


@pytest.mark.django_db
class TestInvites:
    def test_invite_flow_links_user(self, setup, agent):
        from plane.support.models import CustomerContact

        contact = CustomerContact.objects.create(workspace=setup.ws, customer=setup.acme, email="new@acme.test")
        r = client_for(agent).post(f"/api/support/workspaces/{setup.ws.slug}/contacts/{contact.id}/invite/")
        assert r.status_code == 201
        token = r.json()["invite_link"].rsplit("/", 1)[-1]

        # Public preview of the invite
        from rest_framework.test import APIClient

        preview = APIClient().get(f"/api/support/portal/invites/{token}/")
        assert preview.json()["email"] == "new@acme.test"

        # Wrong person cannot accept it
        r = client_for(setup.gina_user).post(f"/api/support/portal/invites/{token}/")
        assert r.status_code == 403

        new_user = make_user("new@acme.test")
        r = client_for(new_user).post(f"/api/support/portal/invites/{token}/")
        assert r.status_code == 200
        contact.refresh_from_db()
        assert contact.user_id == new_user.id

        # Single use
        r = client_for(new_user).post(f"/api/support/portal/invites/{token}/")
        assert r.status_code == 404

    def test_resending_revokes_old_invite(self, setup, agent):
        from plane.support.models import CustomerContact

        contact = CustomerContact.objects.create(workspace=setup.ws, customer=setup.acme, email="x@acme.test")
        url = f"/api/support/workspaces/{setup.ws.slug}/contacts/{contact.id}/invite/"
        first = client_for(agent).post(url).json()["invite_link"].rsplit("/", 1)[-1]
        client_for(agent).post(url)
        from rest_framework.test import APIClient

        assert APIClient().get(f"/api/support/portal/invites/{first}/").status_code == 404
