# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from plane.agile.models import ACTIVE, CLOSED, PLANNED, SprintState
from plane.db.models import (
    Cycle,
    CycleIssue,
    Estimate,
    EstimatePoint,
    Issue,
    IssueAssignee,
    IssueLabel,
    IssueSubscriber,
    IssueType,
    Label,
    Project,
    ProjectMember,
    State,
    User,
    Workspace,
    WorkspaceMember,
)
from plane.tests.conftest import django_db_setup  # noqa: F401
from plane.tests.conftest_external import mock_celery, mock_redis  # noqa: F401
from plane.workitems.models import Component, IssueComponent, IssueExtra, IssueRelease, Release


@pytest.fixture(scope="session")
def django_db_modify_db_settings():
    from django.conf import settings

    settings.DATABASES["default"].setdefault("TEST", {})["NAME"] = "test_plane_jql"


@pytest.fixture(autouse=True)
def _no_celery(mock_celery):  # noqa: F811
    yield


def make_user(email, display_name=""):
    user = User.objects.create(
        email=email,
        username=email.replace("@", "_").replace(".", "_"),
        display_name=display_name or email.split("@")[0].title(),
    )
    user.set_password("pw-123456789")
    user.save()
    return user


def client_for(user):
    client = APIClient()
    client.force_login(user)
    return client


@pytest.fixture
def jql_world(db):
    now = timezone.now()
    alice = make_user("alice@team.test", "Alice Smith")
    bob = make_user("bob@team.test", "Bob Jones")
    admin = make_user("admin@team.test", "Admin User")
    outsider = make_user("eve@team.test", "Eve Outsider")
    guest = make_user("guest@team.test", "Guest User")
    ws_guest = make_user("wsguest@team.test", "WS Guest")

    ws = Workspace.objects.create(name="Team", owner=admin, slug="team")
    for user, role in (
        (alice, 15),
        (bob, 15),
        (admin, 20),
        (outsider, 15),
        (guest, 15),
        (ws_guest, 5),
    ):
        WorkspaceMember.objects.create(workspace=ws, member=user, role=role)

    proj_app = Project.objects.create(name="Apps", identifier="APP", workspace=ws)
    proj_api = Project.objects.create(name="Backend API", identifier="API", workspace=ws)
    proj_secret = Project.objects.create(name="Secret", identifier="SEC", workspace=ws)

    for user, role in ((alice, 15), (bob, 15), (admin, 20), (guest, 5)):
        ProjectMember.objects.create(project=proj_app, member=user, role=role, workspace=ws)
    for user, role in ((alice, 15), (admin, 20)):
        ProjectMember.objects.create(project=proj_api, member=user, role=role, workspace=ws)
    ProjectMember.objects.create(project=proj_secret, member=admin, role=20, workspace=ws)

    # States
    s_todo = State.objects.create(name="Todo", group="unstarted", project=proj_app, workspace=ws, default=True)
    s_prog = State.objects.create(name="In Progress", group="started", project=proj_app, workspace=ws)
    s_done = State.objects.create(name="Done", group="completed", project=proj_app, workspace=ws)
    s_api_todo = State.objects.create(name="Todo", group="unstarted", project=proj_api, workspace=ws, default=True)
    s_sec_todo = State.objects.create(name="Todo", group="unstarted", project=proj_secret, workspace=ws, default=True)

    # Issue types
    t_bug = IssueType.objects.create(workspace=ws, name="Bug")
    t_story = IssueType.objects.create(workspace=ws, name="Story")
    t_epic = IssueType.objects.create(workspace=ws, name="Epic", is_epic=True)

    # Estimates
    est = Estimate.objects.create(name="Points", type="points", project=proj_app, workspace=ws)
    ep_3 = EstimatePoint.objects.create(estimate=est, project=proj_app, workspace=ws, key=3, value="3")
    ep_8 = EstimatePoint.objects.create(estimate=est, project=proj_app, workspace=ws, key=8, value="8")

    # Labels
    lbl_auth = Label.objects.create(name="auth", project=proj_app, workspace=ws, color="#ff0000")
    lbl_ui = Label.objects.create(name="ui", project=proj_app, workspace=ws, color="#00ff00")

    # Sprints (Cycles + SprintState)
    c_active = Cycle.objects.create(
        name="Sprint 1",
        project=proj_app,
        workspace=ws,
        owned_by=admin,
        start_date=now - timedelta(days=3),
        end_date=now + timedelta(days=7),
    )
    SprintState.objects.create(cycle=c_active, project=proj_app, workspace=ws, status=ACTIVE)

    c_future = Cycle.objects.create(name="Sprint 2", project=proj_app, workspace=ws, owned_by=admin)
    SprintState.objects.create(cycle=c_future, project=proj_app, workspace=ws, status=PLANNED)

    c_closed = Cycle.objects.create(name="Sprint 0", project=proj_app, workspace=ws, owned_by=admin)
    SprintState.objects.create(cycle=c_closed, project=proj_app, workspace=ws, status=CLOSED)

    # Releases & Components
    rel_v1 = Release.objects.create(name="v1.0", project=proj_app, workspace=ws)
    rel_v2 = Release.objects.create(name="v2.0", project=proj_app, workspace=ws)
    comp_core = Component.objects.create(name="Core", project=proj_app, workspace=ws)

    # Issues
    epic_1 = Issue.objects.create(
        name="Auth Epic",
        description_html="<p>Epic for authentication</p>",
        project=proj_app,
        workspace=ws,
        state=s_prog,
        type=t_epic,
        priority="high",
    )
    epic_1.created_by = admin
    epic_1.save(disable_auto_set_user=True)

    app_2 = Issue.objects.create(
        name="Fix login crash",
        description_html="<p>OAuth token expires early</p>",
        project=proj_app,
        workspace=ws,
        state=s_prog,
        type=t_bug,
        priority="urgent",
        parent=epic_1,
        estimate_point=ep_8,
        target_date=(now + timedelta(days=2)).date(),
    )
    app_2.created_by = bob
    app_2.save(disable_auto_set_user=True)

    app_3 = Issue.objects.create(
        name="Add search bar",
        description_html="<p>Navbar quick filter</p>",
        project=proj_app,
        workspace=ws,
        state=s_done,
        type=t_story,
        priority="medium",
        estimate_point=ep_3,
    )
    app_3.created_by = alice
    app_3.save(disable_auto_set_user=True)

    api_1 = Issue.objects.create(
        name="Rate limiter",
        description_html="<p>Protect public endpoints</p>",
        project=proj_api,
        workspace=ws,
        state=s_api_todo,
        type=t_story,
        priority="low",
    )
    api_1.created_by = alice
    api_1.save(disable_auto_set_user=True)

    sec_1 = Issue.objects.create(
        name="Secret audit",
        project=proj_secret,
        workspace=ws,
        state=s_sec_todo,
        type=t_bug,
        priority="urgent",
    )

    # Backdate app_3 created_at / updated_at to test relative dates
    Issue.objects.filter(pk=app_3.pk).update(
        created_at=now - timedelta(days=20),
        updated_at=now - timedelta(days=15),
    )

    # Assignees, Watchers, Labels, Sprints, Versions, Components, Extras
    IssueAssignee.objects.create(issue=app_2, assignee=alice, project=proj_app, workspace=ws)
    IssueAssignee.objects.create(issue=app_3, assignee=bob, project=proj_app, workspace=ws)
    IssueSubscriber.objects.create(issue=app_2, subscriber=bob, project=proj_app, workspace=ws)
    IssueLabel.objects.create(issue=app_2, label=lbl_auth, project=proj_app, workspace=ws)
    IssueLabel.objects.create(issue=app_3, label=lbl_ui, project=proj_app, workspace=ws)
    CycleIssue.objects.create(issue=app_2, cycle=c_active, project=proj_app, workspace=ws)
    CycleIssue.objects.create(issue=app_3, cycle=c_closed, project=proj_app, workspace=ws)
    CycleIssue.objects.create(issue=epic_1, cycle=c_future, project=proj_app, workspace=ws)
    IssueRelease.objects.create(issue=app_2, version=rel_v2, kind=IssueRelease.FIX, project=proj_app, workspace=ws)
    IssueRelease.objects.create(issue=app_2, version=rel_v1, kind=IssueRelease.AFFECTS, project=proj_app, workspace=ws)
    IssueComponent.objects.create(issue=app_2, component=comp_core, project=proj_app, workspace=ws)
    IssueExtra.objects.create(
        issue=app_3,
        project=proj_app,
        workspace=ws,
        reporter=bob,
        resolution="Done",
        resolved_at=now - timedelta(days=1),
    )

    return {
        "ws": ws,
        "alice": alice,
        "bob": bob,
        "admin": admin,
        "outsider": outsider,
        "guest": guest,
        "ws_guest": ws_guest,
        "proj_app": proj_app,
        "proj_api": proj_api,
        "proj_secret": proj_secret,
        "epic_1": epic_1,
        "app_2": app_2,
        "app_3": app_3,
        "api_1": api_1,
        "sec_1": sec_1,
        "s_todo": s_todo,
        "s_prog": s_prog,
        "s_done": s_done,
        "c_active": c_active,
        "c_future": c_future,
        "c_closed": c_closed,
        "rel_v1": rel_v1,
        "rel_v2": rel_v2,
        "comp_core": comp_core,
        "now": now,
    }
