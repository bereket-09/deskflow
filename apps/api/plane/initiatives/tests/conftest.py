# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from rest_framework.test import APIClient

from plane.db.models import Issue, IssueType, Project, ProjectMember, State, User, Workspace, WorkspaceMember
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
    admin = make_user("admin@team.test")
    alice = make_user("alice@team.test")  # workspace + project member
    guest = make_user("guest@team.test")  # workspace guest
    outsider = make_user("eve@team.test")  # not in the workspace
    peer = make_user("peer@team.test")  # workspace member, not in the project
    ws = Workspace.objects.create(name="Team", owner=admin, slug="team")
    for user, role in ((admin, 20), (alice, 15), (guest, 5), (peer, 15)):
        WorkspaceMember.objects.create(workspace=ws, member=user, role=role)
    project = Project.objects.create(name="Apps", identifier="APP", workspace=ws)
    other = Project.objects.create(name="Web", identifier="WEB", workspace=ws)
    for user, role in ((alice, 15), (admin, 20)):
        ProjectMember.objects.create(project=project, member=user, role=role, workspace=ws)
    for user, role in ((guest, 5),):
        ProjectMember.objects.create(project=project, member=user, role=role, workspace=ws)

    def states(p):
        mk = lambda n, g, s, **kw: State.objects.create(name=n, group=g, sequence=s, project=p, workspace=ws, **kw)  # noqa: E731
        return {"todo": mk("To Do", "unstarted", 1, default=True), "doing": mk("Doing", "started", 2),
                "done": mk("Done", "completed", 3), "cancelled": mk("Cancelled", "cancelled", 4)}

    st, st2 = states(project), states(other)
    epic_type = IssueType.objects.create(name="Epic", is_epic=True, level=2, workspace=ws)

    def issue(p, s, name, **kw):
        return Issue.objects.create(name=name, project=p, workspace=ws, state=s, **kw)

    return {"ws": ws, "project": project, "other": other, "st": st, "st2": st2, "epic_type": epic_type,
            "issue": issue, "admin": admin, "alice": alice, "guest": guest, "outsider": outsider, "peer": peer}


def url(w, suffix=""):
    return f"/api/initiatives/workspaces/{w['ws'].slug}/{suffix}"
