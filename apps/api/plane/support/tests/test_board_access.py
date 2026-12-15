# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Many customers in one workspace: each customer's people open their own boards and nothing else."""

import pytest

from plane.db.models import Issue, Project, ProjectMember, State, WorkspaceMember
from plane.support.models import Customer, CustomerContact, CustomerInvite
from plane.support.tests.conftest import client_for, make_user

BASE = "/api/support/workspaces/team"
PORTAL = "/api/support/portal"


def board(setup, identifier):
    p = Project.objects.create(name=f"{identifier} board", identifier=identifier, workspace=setup.ws)
    State.objects.create(name="Open", group="unstarted", project=p, workspace=setup.ws, default=True)
    Issue.objects.create(name=f"{identifier} secret item", project=p, workspace=setup.ws)
    return p


def accept_invite(setup, customer, email):
    contact = CustomerContact.objects.create(workspace=setup.ws, customer=customer, email=email)
    invite = CustomerInvite.objects.create(contact=contact)
    user = make_user(email)
    assert client_for(user).post(f"{PORTAL}/invites/{invite.token}/").status_code == 200
    return user


def link(agent, customer, project):
    r = client_for(agent).post(f"{BASE}/customers/{customer.id}/boards/", {"project": str(project.id)}, format="json")
    assert r.status_code == 201


def boards_of(user, ws):
    return set(
        ProjectMember.objects.filter(member=user, workspace=ws, is_active=True).values_list("project__identifier", flat=True)
    )


def can_list_items(user, ws, project):
    return client_for(user).get(f"/api/workspaces/{ws.slug}/projects/{project.id}/issues/").status_code == 200


@pytest.fixture
def three(setup, agent):
    """Acme owns two boards, Globex one, Initech one."""
    initech = Customer.objects.create(workspace=setup.ws, name="Initech", email_domains=["initech.test"])
    b = {k: board(setup, k) for k in ("AC1", "AC2", "GLX", "INI")}
    for cust, keys in ((setup.acme, ("AC1", "AC2")), (setup.globex, ("GLX",)), (initech, ("INI",))):
        for k in keys:
            link(agent, cust, b[k])
    return initech, b


@pytest.mark.django_db
def test_accepting_an_invite_opens_own_boards_only(setup, agent, three):
    initech, b = three
    ann = accept_invite(setup, setup.acme, "ann@acme.test")
    gus = accept_invite(setup, setup.globex, "gus@globex.test")
    ian = accept_invite(setup, initech, "ian@initech.test")

    assert boards_of(ann, setup.ws) == {"AC1", "AC2"}
    assert boards_of(gus, setup.ws) == {"GLX"}
    assert boards_of(ian, setup.ws) == {"INI"}
    for user in (ann, gus, ian):
        assert WorkspaceMember.objects.get(workspace=setup.ws, member=user).role == 5
    # the shared support desk board is never opened to a customer
    assert "SUP" not in boards_of(ann, setup.ws) | boards_of(gus, setup.ws) | boards_of(ian, setup.ws)

    assert can_list_items(ann, setup.ws, b["AC2"])
    for user, other in ((ann, "GLX"), (ann, "INI"), (gus, "AC1"), (gus, "INI"), (ian, "AC1"), (ian, "GLX")):
        assert not can_list_items(user, setup.ws, b[other]), (user.email, other)


@pytest.mark.django_db
def test_board_shared_by_two_customers_opens_to_neither(setup, agent, three):
    _, b = three
    ann = accept_invite(setup, setup.acme, "ann@acme.test")
    gus = accept_invite(setup, setup.globex, "gus@globex.test")
    link(agent, setup.globex, b["AC1"])  # now two customers on AC1
    assert "AC1" not in boards_of(ann, setup.ws)
    assert "AC1" not in boards_of(gus, setup.ws)
    assert boards_of(ann, setup.ws) == {"AC2"}


@pytest.mark.django_db
def test_linking_a_new_board_opens_it_and_unlinking_closes_it(setup, agent, three):
    _, b = three
    ann = accept_invite(setup, setup.acme, "ann@acme.test")
    extra = board(setup, "AC3")
    link(agent, setup.acme, extra)
    assert "AC3" in boards_of(ann, setup.ws)
    client_for(agent).delete(f"{BASE}/customers/{setup.acme.id}/boards/?project={b['AC1'].id}")
    assert boards_of(ann, setup.ws) == {"AC2", "AC3"}


@pytest.mark.django_db
def test_deactivated_contact_loses_the_boards(setup, agent, three):
    ann = accept_invite(setup, setup.acme, "ann@acme.test")
    contact = CustomerContact.objects.get(email="ann@acme.test")
    r = client_for(agent).patch(f"{BASE}/contacts/{contact.id}/", {"is_active": False}, format="json")
    assert r.status_code == 200
    assert boards_of(ann, setup.ws) == set()


@pytest.mark.django_db
def test_staff_who_accept_an_invite_keep_their_role(setup, agent, three):
    _, b = three
    staff = make_user("sam@acme.test")
    WorkspaceMember.objects.create(workspace=setup.ws, member=staff, role=15)
    contact = CustomerContact.objects.create(workspace=setup.ws, customer=setup.acme, email="sam@acme.test")
    invite = CustomerInvite.objects.create(contact=contact)
    assert client_for(staff).post(f"{PORTAL}/invites/{invite.token}/").status_code == 200
    assert WorkspaceMember.objects.get(workspace=setup.ws, member=staff).role == 15
    assert not ProjectMember.objects.filter(member=staff, role=5).exists()
