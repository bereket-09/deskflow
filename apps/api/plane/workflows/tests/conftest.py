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
    alice = make_user("alice@team.test")  # member
    admin = make_user("admin@team.test")  # project admin
    outsider = make_user("eve@team.test")  # workspace member, not in the project
    guest = make_user("guest@team.test")  # project guest
    ws = Workspace.objects.create(name="Team", owner=admin, slug="team")
    for user, role in ((alice, 15), (admin, 20), (outsider, 15), (guest, 5)):
        WorkspaceMember.objects.create(workspace=ws, member=user, role=role)
    project = Project.objects.create(name="Apps", identifier="APP", workspace=ws)
    for user, role in ((alice, 15), (admin, 20), (guest, 5)):
        ProjectMember.objects.create(project=project, member=user, role=role, workspace=ws)

    def state(name, group, seq, **kw):
        return State.objects.create(name=name, group=group, sequence=seq, project=project, workspace=ws, **kw)

    states = {
        "todo": state("To Do", "unstarted", 1, default=True),
        "progress": state("In Progress", "started", 2),
        "review": state("PEER REVIEW", "started", 3),
        "qa": state("Ready for Tests/QA", "started", 4),
        "blocked": state("Blocked", "started", 5),
        "done": state("Done", "completed", 6),
        "cancelled": state("Cancelled", "cancelled", 7),
    }
    issue = Issue.objects.create(name="Fix login", project=project, workspace=ws, state=states["todo"])
    return {"ws": ws, "project": project, "issue": issue, "states": states,
            "alice": alice, "admin": admin, "outsider": outsider, "guest": guest}


def wf_url(w, suffix=""):
    return f"/api/workflows/workspaces/{w['ws'].slug}/projects/{w['project'].id}/{suffix}"


def issue_url(w, issue=None):
    issue = issue or w["issue"]
    return f"/api/workspaces/{w['ws'].slug}/projects/{w['project'].id}/issues/{issue.id}/"


def tr(w, frm, to, **kw):
    s = w["states"]
    return {"from_state_id": str(s[frm].id) if frm else None, "to_state_id": str(s[to].id), **kw}


def save_workflow(w, transitions, **flags):
    body = {"is_enabled": True, "allow_any_to_done": False, "allow_from_any_to_cancelled": False,
            "transitions": transitions, **flags}
    r = client_for(w["admin"]).put(wf_url(w), body, format="json")
    assert r.status_code == 200, r.data
    return r.data
