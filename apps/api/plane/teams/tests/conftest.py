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
    yield mock_celery


def make_user(name):
    email = f"{name}@team.test"
    user = User.objects.create(email=email, username=name, display_name=name)
    user.set_password("pw-123456789")
    user.save()
    return user


def client_for(user):
    client = APIClient()
    client.force_login(user)
    return client


class World:
    pass


@pytest.fixture
def world(db):
    w = World()
    w.admin, w.member, w.guest, w.outsider = (make_user(n) for n in ("admin", "member", "guest", "outsider"))
    w.ws = Workspace.objects.create(name="Ops", owner=w.admin, slug="ops")
    for user, role in ((w.admin, 20), (w.member, 15), (w.guest, 5)):
        WorkspaceMember.objects.create(workspace=w.ws, member=user, role=role)
    w.projects = {}
    w.issues = {}
    for ident, name in (("CTM", "Contoso"), ("TAL", "Tailspin"), ("SUP", "Support"), ("PLAT", "Platform")):
        project = Project.objects.create(name=name, identifier=ident, workspace=w.ws)
        state = State.objects.create(name="Todo", group="unstarted", project=project, workspace=w.ws, default=True)
        w.projects[ident] = project
        w.issues[ident] = Issue.objects.create(name=f"{ident} widget", project=project, workspace=w.ws, state=state)
        ProjectMember.objects.create(project=project, member=w.admin, role=20, workspace=w.ws)
    # the staff member is on SUP, PLAT and CTM; the customer (guest) only on CTM
    for ident in ("SUP", "PLAT", "CTM"):
        ProjectMember.objects.create(project=w.projects[ident], member=w.member, role=15, workspace=w.ws)
    ProjectMember.objects.create(project=w.projects["CTM"], member=w.guest, role=5, workspace=w.ws)
    return w
