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
    admin = make_user("admin@audit.test")
    member = make_user("member@audit.test")
    ws = Workspace.objects.create(name="Audit Team", owner=admin, slug="audit-team")
    WorkspaceMember.objects.create(workspace=ws, member=admin, role=20)
    wm = WorkspaceMember.objects.create(workspace=ws, member=member, role=15)
    project = Project.objects.create(name="Apps", identifier="APP", workspace=ws)
    ProjectMember.objects.create(project=project, member=admin, role=20, workspace=ws)
    State.objects.create(name="Open", group="unstarted", project=project, workspace=ws, default=True)
    issue = Issue.objects.create(name="Mine", project=project, workspace=ws)
    Issue.objects.filter(pk=issue.pk).update(created_by=member)
    return {"ws": ws, "admin": admin, "member": member, "wm": wm, "project": project, "issue": issue}
