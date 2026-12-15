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
    alice = make_user("alice@team.test")  # project member
    bob = make_user("bob@team.test")  # another project member
    admin = make_user("admin@team.test")  # project admin
    outsider = make_user("eve@team.test")  # workspace member, not in the project
    guest = make_user("guest@team.test")  # project guest
    ws = Workspace.objects.create(name="Team", owner=admin, slug="team")
    for user, role in ((alice, 15), (bob, 15), (admin, 20), (outsider, 15), (guest, 5)):
        WorkspaceMember.objects.create(workspace=ws, member=user, role=role)
    project = Project.objects.create(name="Apps", identifier="APP", workspace=ws)
    other = Project.objects.create(name="Secret", identifier="SEC", workspace=ws)
    for user, role in ((alice, 15), (bob, 15), (admin, 20), (guest, 5)):
        ProjectMember.objects.create(project=project, member=user, role=role, workspace=ws)
    ProjectMember.objects.create(project=other, member=admin, role=20, workspace=ws)
    State.objects.create(name="Open", group="unstarted", project=project, workspace=ws, default=True)
    State.objects.create(name="Open", group="unstarted", project=other, workspace=ws, default=True)
    issue = Issue.objects.create(name="Fix login", project=project, workspace=ws)
    secret = Issue.objects.create(name="Hidden", project=other, workspace=ws)
    return {
        "ws": ws, "project": project, "other": other, "issue": issue, "secret": secret,
        "alice": alice, "bob": bob, "admin": admin, "outsider": outsider, "guest": guest,
    }


def logs_url(w, issue=None, project=None):
    issue = issue or w["issue"]
    project = project or issue.project
    return f"/api/time/workspaces/{w['ws'].slug}/projects/{project.id}/issues/{issue.id}/worklogs/"


def time_url(w, issue=None):
    issue = issue or w["issue"]
    return f"/api/time/workspaces/{w['ws'].slug}/projects/{issue.project_id}/issues/{issue.id}/time/"
