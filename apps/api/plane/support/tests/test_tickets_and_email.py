# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.db.models import IssueComment, WorkspaceMember
from plane.support.models import CustomerContact, InboundEmail, OutboundEmail, SupportTicket
from plane.support.services.inbound_email import process_raw_email, strip_quoted_reply

from .conftest import client_for


def raw(from_addr, subject, body, message_id, extra_headers=""):
    return (
        f"From: Someone <{from_addr}>\r\nTo: support@team.test\r\nSubject: {subject}\r\n"
        f"Message-ID: {message_id}\r\n{extra_headers}"
        f"Content-Type: text/plain; charset=utf-8\r\n\r\n{body}\r\n"
    ).encode()


@pytest.mark.django_db
class TestInboundEmail:
    def test_new_email_creates_ticket_for_known_domain(self, setup):
        log = process_raw_email(setup.desk, raw("carol@acme.test", "Link down", "Site B is down", "<m1@acme.test>"))
        assert log.status == "created_ticket"
        ticket = log.ticket
        assert ticket.customer_id == setup.acme.id
        assert ticket.channel == "email"
        assert ticket.issue.name == "Link down"
        # New contact was created and matched to Acme by domain
        assert CustomerContact.objects.get(email="carol@acme.test").customer_id == setup.acme.id

    def test_duplicate_message_is_ignored(self, setup):
        message = raw("carol@acme.test", "Link down", "x", "<dup@acme.test>")
        process_raw_email(setup.desk, message)
        assert process_raw_email(setup.desk, message) is None
        assert SupportTicket.objects.filter(email_thread_id="<dup@acme.test>").count() == 1

    def test_reply_threads_by_in_reply_to(self, setup):
        first = process_raw_email(setup.desk, raw("carol@acme.test", "Link down", "x", "<t1@acme.test>")).ticket
        OutboundEmail.objects.create(ticket=first, message_id="<ours-1@team.test>", to_address="carol@acme.test")
        log = process_raw_email(
            setup.desk,
            raw(
                "carol@acme.test",
                "Re: [SUP-3] Link down",
                "Still down.\n\nOn Mon, 1 Dec 2026 at 10:00, Support wrote:\n> We are looking",
                "<t2@acme.test>",
                "In-Reply-To: <ours-1@team.test>\r\n",
            ),
        )
        assert log.status == "added_reply"
        assert log.ticket_id == first.id
        comment = IssueComment.objects.filter(issue=first.issue).latest("created_at")
        assert comment.access == "EXTERNAL"
        assert "Still down" in comment.comment_html
        assert "We are looking" not in comment.comment_html

    def test_reply_threads_by_subject_key(self, setup):
        key = f"{setup.project.identifier}-{setup.alice_ticket.issue.sequence_id}"
        log = process_raw_email(
            setup.desk, raw("alice@acme.test", f"Re: [{key}] SMS", "Any update?", "<k1@acme.test>")
        )
        assert log.status == "added_reply"
        assert log.ticket_id == setup.alice_ticket.id

    def test_customer_reply_moves_waiting_ticket_back(self, setup):
        issue = setup.alice_ticket.issue
        issue.state = setup.waiting
        issue.save()
        key = f"{setup.project.identifier}-{issue.sequence_id}"
        process_raw_email(setup.desk, raw("alice@acme.test", f"Re: [{key}] x", "here you go", "<w1@acme.test>"))
        issue.refresh_from_db()
        assert issue.state_id == setup.open_state.id

    def test_auto_replies_are_dropped(self, setup):
        log = process_raw_email(
            setup.desk,
            raw("alice@acme.test", "Out of office", "away", "<ooo@acme.test>", "Auto-Submitted: auto-replied\r\n"),
        )
        assert log.status == "ignored_autoreply"
        log = process_raw_email(setup.desk, raw("mailer-daemon@acme.test", "Undeliverable", "x", "<b@acme.test>"))
        assert log.status == "ignored_autoreply"

    def test_own_address_is_ignored(self, setup):
        log = process_raw_email(setup.desk, raw("support@team.test", "loop", "x", "<loop@team.test>"))
        assert log.status == "ignored_autoreply"

    def test_unknown_sender_policy(self, setup):
        setup.desk.accept_unknown_senders = False
        setup.desk.save()
        log = process_raw_email(setup.desk, raw("stranger@random.test", "hi", "x", "<s1@random.test>"))
        assert log.status == "ignored_unknown_sender"
        setup.desk.accept_unknown_senders = True
        setup.desk.save()
        log = process_raw_email(setup.desk, raw("stranger@random.test", "hi", "x", "<s2@random.test>"))
        assert log.status == "created_ticket"
        assert log.ticket.customer_id is None

    def test_webhook_requires_secret(self, setup):
        from rest_framework.test import APIClient

        body = raw("carol@acme.test", "via webhook", "x", "<wh1@acme.test>")
        url = f"/api/support/inbound/{setup.desk.id}/"
        bad = APIClient().post(url, body, content_type="message/rfc822", HTTP_X_SUPPORT_SECRET="nope")
        assert bad.status_code == 404
        ok = APIClient().post(
            url, body, content_type="message/rfc822", HTTP_X_SUPPORT_SECRET=setup.desk.inbound_webhook_secret
        )
        assert ok.status_code == 200
        assert InboundEmail.objects.get(message_id="<wh1@acme.test>").status == "created_ticket"


def test_strip_quoted_reply():
    text = "Thanks, that fixed it.\n\n-- \nCarol\n\nOn Tue, 2 Dec 2026, Support wrote:\n> old"
    assert strip_quoted_reply(text) == "Thanks, that fixed it."


@pytest.mark.django_db
class TestTeamApi:
    def test_queues(self, setup, agent):
        c = client_for(agent)
        url = f"/api/support/workspaces/{setup.ws.slug}/desks/{setup.desk.id}/queues/"
        assert len(c.get(url + "unassigned/").json()["results"]) == 2
        setup.alice_ticket.issue.assignees.add(agent, through_defaults={"project": setup.project, "workspace": setup.ws})
        assert [t["id"] for t in c.get(url + "mine/").json()["results"]] == [str(setup.alice_ticket.id)]
        assert len(c.get(url + "unassigned/").json()["results"]) == 1
        assert c.get(url + "bogus/").status_code == 400

    def test_queue_orders_by_priority(self, setup, agent):
        gina_issue = setup.gina_ticket.issue
        gina_issue.priority = "urgent"
        gina_issue.save()
        r = client_for(agent).get(
            f"/api/support/workspaces/{setup.ws.slug}/desks/{setup.desk.id}/queues/open/"
        ).json()["results"]
        assert r[0]["id"] == str(setup.gina_ticket.id)
        assert r[0]["priority_label"] == "P1"

    def test_public_reply_sets_first_response(self, setup, agent):
        IssueComment.objects.create(
            issue=setup.alice_ticket.issue, project=setup.project, workspace=setup.ws, comment_html="<p>hello</p>",
            actor=agent, access="EXTERNAL",
        )
        setup.alice_ticket.refresh_from_db()
        assert setup.alice_ticket.first_response_at is not None

    def test_internal_note_does_not_count_as_response(self, setup, agent):
        IssueComment.objects.create(
            issue=setup.alice_ticket.issue, project=setup.project, workspace=setup.ws, comment_html="<p>note</p>",
            actor=agent, access="INTERNAL",
        )
        setup.alice_ticket.refresh_from_db()
        assert setup.alice_ticket.first_response_at is None

    def test_agent_logs_phone_ticket(self, setup, agent):
        r = client_for(agent).post(
            f"/api/support/workspaces/{setup.ws.slug}/tickets/",
            {"desk": str(setup.desk.id), "name": "Called about outage", "contact": str(setup.alice.id), "priority": "high"},
            format="json",
        )
        assert r.status_code == 201
        assert r.json()["channel"] == "phone"
        assert r.json()["customer"] == str(setup.acme.id)

    def test_merge_refuses_cross_customer(self, setup, agent):
        WorkspaceMember.objects.filter(member=agent).update(role=15)
        r = client_for(agent).post(
            f"/api/support/workspaces/{setup.ws.slug}/tickets/{setup.alice_ticket.id}/merge/",
            {"into": str(setup.gina_ticket.id)},
            format="json",
        )
        assert r.status_code == 403  # only an admin may merge across customers

    def test_customer_detail_has_history(self, setup, agent):
        r = client_for(agent).get(f"/api/support/workspaces/{setup.ws.slug}/customers/{setup.acme.id}/")
        assert r.status_code == 200
        assert r.json()["stats"]["total"] == 1
        assert {c["email"] for c in r.json()["contacts"]} == {"alice@acme.test", "bob@acme.test"}
