# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from rest_framework.test import APIClient

from plane.db.models import Label, Project, ProjectMember, State, User, Workspace, WorkspaceMember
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
    admin = make_user("admin@rec.test")
    member = make_user("member@rec.test")
    guest = make_user("guest@rec.test")
    outsider = make_user("eve@rec.test")
    ws = Workspace.objects.create(name="Rec Team", owner=admin, slug="rec-team", timezone="Europe/Berlin")
    for user, role in ((admin, 20), (member, 15), (guest, 5), (outsider, 15)):
        WorkspaceMember.objects.create(workspace=ws, member=user, role=role)
    project = Project.objects.create(name="Ops", identifier="OPS", workspace=ws)
    for user, role in ((admin, 20), (member, 15), (guest, 5)):
        ProjectMember.objects.create(project=project, member=user, role=role, workspace=ws)
    todo = State.objects.create(name="Todo", group="unstarted", project=project, workspace=ws, default=True)
    label = Label.objects.create(name="routine", project=project, workspace=ws)
    return {"ws": ws, "project": project, "admin": admin, "member": member, "guest": guest, "outsider": outsider,
            "todo": todo, "label": label}


def base_url(w, suffix="rules/"):
    return f"/api/recurring/workspaces/{w['ws'].slug}/projects/{w['project'].id}/{suffix}"


def body(w, **kw):
    data = {
        "name": "Weekly backup check", "title": "Check backups", "description_html": "<p>Verify</p>", "priority": "high",
        "state_id": str(w["todo"].id), "assignee_ids": [str(w["member"].id)], "label_ids": [str(w["label"].id)],
        "frequency": "weekly", "weekdays": [0], "run_time": "09:00", "start_date": "2026-01-01", "timezone": "UTC",
    }
    data.update(kw)
    return data
