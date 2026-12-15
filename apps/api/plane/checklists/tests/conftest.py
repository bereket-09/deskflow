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
    alice = make_user("alice@checklists.test")  # project member (role 15)
    bob = make_user("bob@checklists.test")  # project member (role 15)
    admin = make_user("admin@checklists.test")  # project admin (role 20)
    outsider = make_user("eve@checklists.test")  # workspace member, not in project
    guest = make_user("guest@checklists.test")  # project guest (role 5)

    ws = Workspace.objects.create(name="Checklist Team", owner=admin, slug="chk-team")
    for user, role in ((alice, 15), (bob, 15), (admin, 20), (outsider, 15), (guest, 5)):
        WorkspaceMember.objects.create(workspace=ws, member=user, role=role)

    project = Project.objects.create(name="Apps", identifier="APP", workspace=ws)
    other = Project.objects.create(name="Secret", identifier="SEC", workspace=ws)

    for user, role in ((alice, 15), (bob, 15), (admin, 20), (guest, 5)):
        ProjectMember.objects.create(project=project, member=user, role=role, workspace=ws)
    ProjectMember.objects.create(project=other, member=admin, role=20, workspace=ws)

    State.objects.create(name="Open", group="unstarted", project=project, workspace=ws, default=True)
    State.objects.create(name="Open", group="unstarted", project=other, workspace=ws, default=True)

    issue = Issue.objects.create(name="Release v1", project=project, workspace=ws)
    issue2 = Issue.objects.create(name="Release v2", project=project, workspace=ws)
    secret = Issue.objects.create(name="Hidden", project=other, workspace=ws)

    return {
        "ws": ws,
        "project": project,
        "other": other,
        "issue": issue,
        "issue2": issue2,
        "secret": secret,
        "alice": alice,
        "bob": bob,
        "admin": admin,
        "outsider": outsider,
        "guest": guest,
    }


def base_url(w, project=None):
    project = project or w["project"]
    return f"/api/checklists/workspaces/{w['ws'].slug}/projects/{project.id}"


def checklists_url(w, issue=None, project=None):
    issue = issue or w["issue"]
    project = project or w["project"]
    return f"{base_url(w, project)}/issues/{issue.id}/checklists/"


def checklist_detail_url(w, checklist_id, project=None):
    return f"{base_url(w, project)}/checklists/{checklist_id}/"


def items_url(w, checklist_id, project=None):
    return f"{base_url(w, project)}/checklists/{checklist_id}/items/"


def item_detail_url(w, item_id, project=None):
    return f"{base_url(w, project)}/items/{item_id}/"


def reorder_url(w, project=None):
    return f"{base_url(w, project)}/items/reorder/"


def progress_url(w, project=None):
    return f"{base_url(w, project)}/progress/"


def templates_url(w, project=None):
    return f"{base_url(w, project)}/templates/"


def template_detail_url(w, template_id, project=None):
    return f"{base_url(w, project)}/templates/{template_id}/"


def apply_template_url(w, issue=None, project=None):
    issue = issue or w["issue"]
    return f"{base_url(w, project)}/issues/{issue.id}/apply-template/"
