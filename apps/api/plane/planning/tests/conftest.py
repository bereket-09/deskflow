# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from rest_framework.test import APIClient

from plane.db.models import Issue, Project, ProjectMember, State, User, Workspace, WorkspaceMember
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
    member = make_user("member@planning.test")
    guest = make_user("guest@planning.test")
    outsider = make_user("eve@planning.test")
    ws = Workspace.objects.create(name="Plan Team", owner=member, slug="plan-team")
    for user, role in ((member, 15), (guest, 5), (outsider, 15)):
        WorkspaceMember.objects.create(workspace=ws, member=user, role=role)
    project = Project.objects.create(name="Apps", identifier="APP", workspace=ws)
    for user, role in ((member, 15), (guest, 5)):
        ProjectMember.objects.create(project=project, member=user, role=role, workspace=ws)
    State.objects.create(name="Open", group="unstarted", project=project, workspace=ws, default=True)
    from datetime import date

    def make(name, start, target):
        return Issue.objects.create(
            name=name, project=project, workspace=ws, start_date=date.fromisoformat(start), target_date=date.fromisoformat(target)
        )

    return {
        "ws": ws,
        "project": project,
        "member": member,
        "guest": guest,
        "outsider": outsider,
        "a": make("Design", "2026-01-05", "2026-01-09"),
        "b": make("Build", "2026-01-10", "2026-01-16"),
        "c": make("Ship", "2026-01-17", "2026-01-18"),
        "make": make,
    }


def url(w, tail):
    return f"/api/planning/workspaces/{w['ws'].slug}/projects/{w['project'].id}/{tail}"
