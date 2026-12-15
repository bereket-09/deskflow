# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from rest_framework.test import APIClient

from plane.db.models import (
    Issue,
    IssueAssignee,
    Label,
    Project,
    ProjectMember,
    State,
    User,
    Workspace,
    WorkspaceMember,
)
from plane.slackbridge.models import SlackChannelHook
from plane.tests.conftest import django_db_setup  # noqa: F401
from plane.tests.conftest_external import mock_celery, mock_redis  # noqa: F401

WEBHOOK = "https://hooks.slack.com/services/T000/B000/abcdefSECRETwxyz"


@pytest.fixture(autouse=True)
def _no_celery(mock_celery):  # noqa: F811
    yield mock_celery


def make_user(email, name=""):
    user = User.objects.create(email=email, username=email.replace("@", "_").replace(".", "_"), display_name=name)
    user.set_password("pw-123456789")
    user.save()
    return user


def client_for(user):
    client = APIClient()
    client.force_login(user)
    return client


@pytest.fixture
def world(db):
    alice = make_user("alice@team.test", "alice")
    admin = make_user("admin@team.test", "admin")
    guest = make_user("guest@team.test", "guest")
    outsider = make_user("eve@team.test", "eve")
    ws = Workspace.objects.create(name="Team", owner=admin, slug="team")
    for user, role in ((alice, 15), (admin, 20), (guest, 5), (outsider, 15)):
        WorkspaceMember.objects.create(workspace=ws, member=user, role=role)
    project = Project.objects.create(name="Apps", identifier="APP", workspace=ws)
    for user, role in ((alice, 15), (admin, 20), (guest, 5)):
        ProjectMember.objects.create(project=project, member=user, role=role, workspace=ws)
    todo = State.objects.create(name="Todo", group="unstarted", project=project, workspace=ws, default=True)
    done = State.objects.create(name="Done", group="completed", project=project, workspace=ws)
    issue = Issue.objects.create(name="Fix <login> & more", project=project, workspace=ws, state=todo, priority="high")
    IssueAssignee.objects.create(issue=issue, assignee=alice, project=project, workspace=ws)
    return {
        "ws": ws, "project": project, "issue": issue, "todo": todo, "done": done,
        "alice": alice, "admin": admin, "guest": guest, "outsider": outsider,
    }


def make_hook(world, **overrides):
    hook = SlackChannelHook(project=world["project"], name="eng", events=["created", "state_changed"])
    hook.webhook_url = WEBHOOK
    for key, value in overrides.items():
        setattr(hook, key, value)
    hook.save()
    return hook


def hooks_url(w, hook=None, suffix=""):
    base = f"/api/slack/workspaces/{w['ws'].slug}/projects/{w['project'].id}/hooks/"
    return base + (f"{hook.id}/" if hook else "") + suffix
