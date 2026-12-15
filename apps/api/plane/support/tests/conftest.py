# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from unittest.mock import patch

import pytest
from rest_framework.test import APIClient

from plane.db.models import Project, ProjectMember, State, User, Workspace, WorkspaceMember
from plane.support.models import Customer, CustomerContact, SupportDesk, TicketChannel
from plane.support.services.tickets import create_ticket
from plane.tests.conftest import django_db_setup  # noqa: F401
from plane.tests.conftest_external import mock_celery, mock_redis  # noqa: F401


@pytest.fixture(autouse=True)
def _no_celery(mock_celery):  # noqa: F811
    """Background tasks (activity, email) are not run in these tests."""
    yield


@pytest.fixture(autouse=True)
def _no_s3():
    with patch("plane.support.services.attachments.S3Storage") as storage:
        storage.return_value.upload_file.return_value = True
        yield storage


def make_user(email):
    user = User.objects.create(email=email, username=email.split("@")[0] + "_" + email.split("@")[1].split(".")[0])
    user.set_password("pw-123456789")
    user.save()
    return user


@pytest.fixture
def agent(db):
    return make_user("agent@team.test")


@pytest.fixture
def setup(db, agent):
    ws = Workspace.objects.create(name="Team", owner=agent, slug="team")
    WorkspaceMember.objects.create(workspace=ws, member=agent, role=20)
    project = Project.objects.create(name="Support", identifier="SUP", workspace=ws)
    ProjectMember.objects.create(project=project, member=agent, role=20, workspace=ws)
    open_state = State.objects.create(name="Open", group="unstarted", project=project, workspace=ws, default=True)
    waiting = State.objects.create(name="Waiting on customer", group="started", project=project, workspace=ws)
    done = State.objects.create(name="Done", group="completed", project=project, workspace=ws)
    desk = SupportDesk.objects.create(
        project=project,
        workspace=ws,
        waiting_state=waiting,
        reopen_state=open_state,
        email_address="support@team.test",
    )
    acme = Customer.objects.create(workspace=ws, name="Acme", email_domains=["acme.test"])
    globex = Customer.objects.create(workspace=ws, name="Globex", email_domains=["globex.test"])

    alice_user = make_user("alice@acme.test")
    bob_user = make_user("bob@acme.test")
    gina_user = make_user("gina@globex.test")
    alice = CustomerContact.objects.create(workspace=ws, customer=acme, email="alice@acme.test", user=alice_user)
    bob = CustomerContact.objects.create(
        workspace=ws, customer=acme, email="bob@acme.test", user=bob_user, can_view_organisation_tickets=False
    )
    gina = CustomerContact.objects.create(workspace=ws, customer=globex, email="gina@globex.test", user=gina_user)

    alice_ticket = create_ticket(
        desk=desk, name="Acme: SMS not delivered", description_html="<p>x</p>", contact=alice, channel=TicketChannel.PORTAL
    )
    gina_ticket = create_ticket(
        desk=desk, name="Globex: billing secret", description_html="<p>y</p>", contact=gina, channel=TicketChannel.PORTAL
    )

    class S:
        pass

    s = S()
    s.ws, s.project, s.desk, s.acme, s.globex = ws, project, desk, acme, globex
    s.open_state, s.waiting, s.done = open_state, waiting, done
    s.alice, s.bob, s.gina = alice, bob, gina
    s.alice_user, s.bob_user, s.gina_user = alice_user, bob_user, gina_user
    s.alice_ticket, s.gina_ticket = alice_ticket, gina_ticket
    return s


def client_for(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c
