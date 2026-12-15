# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from rest_framework.test import APIClient

from plane.db.models import Issue, Label, Project, ProjectMember, State, User, Workspace, WorkspaceMember
from plane.tests.conftest import django_db_setup  # noqa: F401
from plane.tests.conftest_external import mock_celery, mock_redis  # noqa: F401
from plane.workitems.models import CustomField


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
    admin = make_user("admin@auto.test")
    member = make_user("member@auto.test")
    outsider = make_user("eve@auto.test")
    ws = Workspace.objects.create(name="Auto Team", owner=admin, slug="auto-team")
    for user, role in ((admin, 20), (member, 15), (outsider, 15)):
        WorkspaceMember.objects.create(workspace=ws, member=user, role=role)
    project = Project.objects.create(name="Apps", identifier="APP", workspace=ws)
    ProjectMember.objects.create(project=project, member=admin, role=20, workspace=ws)
    ProjectMember.objects.create(project=project, member=member, role=15, workspace=ws)
    todo = State.objects.create(name="Todo", group="unstarted", project=project, workspace=ws, default=True)
    done = State.objects.create(name="Done", group="completed", project=project, workspace=ws)
    label = Label.objects.create(name="infra", project=project, workspace=ws)
    field = CustomField.objects.create(project=project, name="Customer impact", field_type="number")
    return {"ws": ws, "project": project, "admin": admin, "member": member, "outsider": outsider, "todo": todo,
            "done": done, "label": label, "field": field}
