# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from plane.db.models import (
    Cycle, CycleIssue, Estimate, EstimatePoint, Issue, Project, ProjectMember, State, User, Workspace, WorkspaceMember,
)
from plane.tests.conftest import django_db_setup  # noqa: F401
from plane.tests.conftest_external import mock_celery, mock_redis  # noqa: F401


@pytest.fixture(autouse=True)
def _no_celery(mock_celery):  # noqa: F811
    yield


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
    alice = make_user("alice@team.test")
    admin = make_user("admin@team.test")
    outsider = make_user("eve@team.test")
    guest = make_user("guest@team.test")
    ws = Workspace.objects.create(name="Team", owner=admin, slug="team")
    for user, role in ((alice, 15), (admin, 20), (outsider, 15), (guest, 5)):
        WorkspaceMember.objects.create(workspace=ws, member=user, role=role)
    project = Project.objects.create(name="Apps", identifier="APP", workspace=ws, cycle_view=True)
    for user, role in ((alice, 15), (admin, 20), (guest, 5)):
        ProjectMember.objects.create(project=project, member=user, role=role, workspace=ws)
    todo = State.objects.create(name="Todo", group="unstarted", project=project, workspace=ws, default=True)
    done = State.objects.create(name="Done", group="completed", project=project, workspace=ws)
    estimate = Estimate.objects.create(name="Points", project=project, workspace=ws)
    points = {v: EstimatePoint.objects.create(estimate=estimate, key=i, value=str(v), project=project, workspace=ws)
              for i, v in enumerate((1, 2, 3, 5))}
    now = timezone.now()
    active = Cycle.objects.create(name="Sprint 1", project=project, workspace=ws, owned_by=admin,
                                  start_date=now - timedelta(days=3), end_date=now + timedelta(days=4))
    future = Cycle.objects.create(name="Sprint 2", project=project, workspace=ws, owned_by=admin,
                                  start_date=now + timedelta(days=5), end_date=now + timedelta(days=12))
    old = Cycle.objects.create(name="Sprint 0", project=project, workspace=ws, owned_by=admin,
                               start_date=now - timedelta(days=30), end_date=now - timedelta(days=20))

    def issue(name, state=todo, point=None, cycle=None):
        obj = Issue.objects.create(name=name, project=project, workspace=ws, state=state,
                                   estimate_point=points[point] if point else None)
        if cycle:
            CycleIssue.objects.create(issue=obj, cycle=cycle, project=project, workspace=ws)
        return obj

    return {
        "ws": ws, "project": project, "alice": alice, "admin": admin, "outsider": outsider, "guest": guest,
        "todo": todo, "done": done, "active": active, "future": future, "old": old, "issue": issue,
    }


def url(w, path):
    return f"/api/agile/workspaces/{w['ws'].slug}/projects/{w['project'].id}/{path}"
