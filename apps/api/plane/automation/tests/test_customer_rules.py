# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The customer rules ported from Jira automation: assigned to a customer -> Waiting on customer; customer comments -> Follow-up + SupportTeam."""

import pytest

from plane.automation import engine
from plane.automation.tests.conftest import client_for, make_user
from plane.automation.tests.test_automation import activity, make_rule
from plane.db.models import Issue, IssueAssignee, IssueActivity, ProjectMember, State, WorkspaceMember


@pytest.fixture
def people(world):
    customer = make_user("fredrik@customer.test")
    support = make_user("supportteam@auto.test")
    WorkspaceMember.objects.create(workspace=world["ws"], member=customer, role=5)
    WorkspaceMember.objects.create(workspace=world["ws"], member=support, role=15)
    ProjectMember.objects.create(project=world["project"], member=customer, role=5, workspace=world["ws"])
    ProjectMember.objects.create(project=world["project"], member=support, role=15, workspace=world["ws"])
    waiting = State.objects.create(name="Waiting on customer", group="started", project=world["project"], workspace=world["ws"])
    follow = State.objects.create(name="Follow-up", group="started", project=world["project"], workspace=world["ws"])
    return {"customer": customer, "support": support, "waiting": waiting, "follow": follow}


@pytest.fixture
def item(world):
    return Issue.objects.create(name="Gateway offline", project=world["project"], workspace=world["ws"], state=world["todo"])


def waiting_rule(world, people):
    return make_rule(world, "field_changed", [{"type": "transition", "state_id": str(people["waiting"].id)}],
                     config={"field": "assignees", "assignee_is": "customer"})


@pytest.mark.django_db
def test_assigning_a_customer_moves_the_item_to_waiting_on_customer(world, people, item):
    waiting_rule(world, people)
    activity(item, world["member"], "assignees", new="Fredrik", new_identifier=people["customer"].id)
    engine.process_activities(item.id, 1)
    item.refresh_from_db()
    assert item.state_id == people["waiting"].id


@pytest.mark.django_db
def test_assigning_staff_does_not_move_the_item(world, people, item):
    waiting_rule(world, people)
    activity(item, world["member"], "assignees", new="Support", new_identifier=people["support"].id)
    engine.process_activities(item.id, 1)
    item.refresh_from_db()
    assert item.state_id == world["todo"].id


@pytest.mark.django_db
def test_customer_comment_moves_to_follow_up_and_hands_to_support_team(world, people, item):
    make_rule(world, "comment_added", [
        {"type": "transition", "state_id": str(people["follow"].id)},
        {"type": "assign", "to": "user", "user_id": str(people["support"].id)},
    ], config={"author_is": "customer"})
    waiting_rule(world, people)
    IssueAssignee.objects.create(issue=item, assignee=people["customer"], project=world["project"], workspace=world["ws"])
    # a staff comment does nothing
    activity(item, world["member"], "comment", verb="created", epoch=1)
    engine.process_activities(item.id, 1)
    item.refresh_from_db()
    assert item.state_id == world["todo"].id
    # the customer's comment does
    activity(item, people["customer"], "comment", verb="created", epoch=2)
    engine.process_activities(item.id, 2)
    item.refresh_from_db()
    assert item.state_id == people["follow"].id
    assert list(IssueAssignee.objects.filter(issue=item).values_list("assignee_id", flat=True)) == [people["support"].id]


@pytest.mark.django_db
def test_a_customer_can_be_picked_as_assignee(world, people, item):
    c = client_for(world["member"])
    url = f"/api/workspaces/{world['ws'].slug}/projects/{world['project'].id}/issues/{item.id}/"
    assert c.patch(url, {"assignee_ids": [str(people["customer"].id)]}, format="json").status_code in (200, 204)
    assert IssueAssignee.objects.filter(issue=item, assignee=people["customer"]).exists()
