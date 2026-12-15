# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from rest_framework.test import APIClient

from plane.db.models import Issue, IssueAssignee, Project, ProjectMember, State, User, Workspace, WorkspaceMember
from plane.roles.models import Role, RoleAssignment
from plane.tests.conftest import django_db_setup  # noqa: F401
from plane.tests.conftest_external import mock_celery, mock_redis  # noqa: F401


@pytest.fixture(autouse=True)
def _no_celery(mock_celery):  # noqa: F811
    yield


@pytest.fixture(autouse=True)
def _reset_field_rules_memo():
    """Tests that set field rules leave the "any role restricts fields" memo True after their rows roll back;
    put it back so query-count tests elsewhere in the same run are not affected."""
    yield
    from plane.roles import middleware

    middleware._memo.update(value=False, epoch=middleware._epoch())


def make_user(email):
    user = User.objects.create(email=email, username=email.replace("@", "_").replace(".", "_"))
    user.set_password("pw-123456789")
    user.save()
    return user


def client_for(user):
    client = APIClient()
    client.force_login(user)
    return client


@pytest.fixture
def world(db):
    """Workspace admin, project admin, a plain Member and a Member holding a custom role (no permissions yet)."""
    wsadmin = make_user("wsadmin@team.test")
    padmin = make_user("padmin@team.test")
    plain = make_user("plain@team.test")
    holder = make_user("holder@team.test")
    guest = make_user("guest@team.test")
    ws = Workspace.objects.create(name="Team", owner=wsadmin, slug="team")
    for user, role in ((wsadmin, 20), (padmin, 15), (plain, 15), (holder, 15), (guest, 5)):
        WorkspaceMember.objects.create(workspace=ws, member=user, role=role)
    project = Project.objects.create(name="Apps", identifier="APP", workspace=ws)
    for user, role in ((padmin, 20), (plain, 15), (holder, 15), (guest, 5)):
        ProjectMember.objects.create(project=project, member=user, role=role, workspace=ws)
    State.objects.create(name="Open", group="unstarted", project=project, workspace=ws, default=True)
    issue = Issue.objects.create(name="Fix login", project=project, workspace=ws, created_by=padmin)
    role = Role.objects.create(workspace=ws, name="Contractor", base_role=15, permissions=[])
    RoleAssignment.objects.create(project=project, member=holder, role=role)
    return {
        "ws": ws, "project": project, "issue": issue, "role": role,
        "wsadmin": wsadmin, "padmin": padmin, "plain": plain, "holder": holder, "guest": guest,
    }


def grant(world, *perms):
    world["role"].permissions = list(perms)
    world["role"].save()


def assign_issue(world, user):
    IssueAssignee.objects.create(issue=world["issue"], assignee=user, project=world["project"], workspace=world["ws"])


@pytest.fixture(autouse=True)
def _gac2_off_switch(monkeypatch):
    """Evidence helper: with GAC2_OFF=1 the round-2 checks are neutralised, so test_gac2.py shows what fails without them."""
    import os

    if not os.environ.get("GAC2_OFF"):
        yield
        return
    from django.db.models import Q

    from plane.app.views.cycle import archive as cycle_archive
    from plane.app.views.cycle import base as cycle_base
    from plane.app.views.issue import base as issue_base
    from plane.roles import guards, restrictions, services
    from plane.slackbridge import tasks as slack_tasks
    from plane.timetracking import views as time_views

    def keep_issue_scope(original):
        return lambda qs, ref="pk": original(qs) if ref == "pk" else qs

    off = keep_issue_scope(restrictions.hide_restricted)
    monkeypatch.setattr(restrictions, "hide_restricted", off)
    monkeypatch.setattr(issue_base, "hide_restricted", lambda qs, ref="pk": qs)
    monkeypatch.setattr(time_views, "hide_restricted", off)
    monkeypatch.setattr(restrictions, "visible_issue_q", lambda ref: Q())
    monkeypatch.setattr(cycle_base, "visible_issue_q", lambda ref: Q())
    monkeypatch.setattr(cycle_archive, "visible_issue_q", lambda ref: Q())
    monkeypatch.setattr(restrictions, "restricted_issue_ids", lambda ids: set())
    monkeypatch.setattr(slack_tasks, "restricted_issue_ids", lambda ids: set())
    monkeypatch.setattr(guards, "check_restricted_item", lambda *a, **k: None)
    monkeypatch.setattr(guards, "check_field_writes", lambda *a, **k: None)
    monkeypatch.setattr(guards, "strip_hidden_field_params", lambda *a, **k: None)
    monkeypatch.setattr(services, "require_edit_items", lambda *a, **k: None)
    yield
