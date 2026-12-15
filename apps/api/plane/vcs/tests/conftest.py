# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import hashlib
import hmac
import json

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from plane.db.models import (
    Issue,
    IssueActivity,
    Project,
    ProjectMember,
    State,
    User,
    Workspace,
    WorkspaceMember,
)
from plane.tests.conftest import django_db_setup  # noqa: F401
from plane.tests.conftest_external import mock_celery, mock_redis  # noqa: F401
from plane.vcs.models import VcsConnection, generate_secret

SECRET = "s3cret-value"


@pytest.fixture(autouse=True)
def _no_celery(mock_celery):  # noqa: F811
    cache.clear()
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
    admin = make_user("admin@team.test", "admin")
    member = make_user("member@team.test", "member")
    guest = make_user("guest@team.test", "guest")
    ws = Workspace.objects.create(name="Team", owner=admin, slug="team")
    for user, role in ((admin, 20), (member, 15), (guest, 5)):
        WorkspaceMember.objects.create(workspace=ws, member=user, role=role)
    tal = Project.objects.create(name="Fabrikam", identifier="TAL", workspace=ws)
    for user, role in ((admin, 20), (member, 15), (guest, 5)):
        ProjectMember.objects.create(project=tal, member=user, role=role, workspace=ws)
    todo = State.objects.create(name="Todo", group="unstarted", project=tal, workspace=ws, default=True)
    done = State.objects.create(name="Done", group="completed", project=tal, workspace=ws)
    issues = {}
    for n in (12, 13):
        issue = Issue.objects.create(name=f"Item {n}", project=tal, workspace=ws, state=todo)
        Issue.objects.filter(pk=issue.pk).update(sequence_id=n)  # save() numbers items itself
        issue.refresh_from_db()
        issues[n] = issue
    # another workspace that also has a TAL project
    other_ws = Workspace.objects.create(name="Other", owner=member, slug="other")
    other = Project.objects.create(name="Other TAL", identifier="TAL", workspace=other_ws)
    other_state = State.objects.create(name="Todo", group="unstarted", project=other, workspace=other_ws, default=True)
    other_issue = Issue.objects.create(name="Elsewhere", project=other, workspace=other_ws, state=other_state)
    Issue.objects.filter(pk=other_issue.pk).update(sequence_id=12)
    return {"ws": ws, "tal": tal, "todo": todo, "done": done, "issues": issues, "admin": admin, "member": member,
            "guest": guest, "other_issue": other_issue}


def make_conn(world, provider="github", **extra):
    conn = VcsConnection(workspace=world["ws"], provider=provider, name="repo", created_by=world["admin"], **extra)
    conn.secret = SECRET
    conn.save()
    return conn


def hook_url(conn):
    return f"/api/vcs/hooks/{conn.id}/"


def gh_post(conn, event, payload, secret=SECRET, signature=None):
    body = json.dumps(payload).encode()
    sig = signature or "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return APIClient().post(
        hook_url(conn), data=body, content_type="application/json",
        HTTP_X_HUB_SIGNATURE_256=sig, HTTP_X_GITHUB_EVENT=event,
    )


def gl_post(conn, event, payload, token=SECRET):
    return APIClient().post(
        hook_url(conn), data=json.dumps(payload), content_type="application/json",
        HTTP_X_GITLAB_TOKEN=token, HTTP_X_GITLAB_EVENT=event,
    )


def pr_payload(number=7, title="Fix TAL-12 login", action="opened", merged=False, state="open", draft=False,
               body="", head="feature/x"):
    return {
        "action": action,
        "repository": {"full_name": "acme/app", "html_url": "https://github.com/acme/app"},
        "pull_request": {
            "number": number, "title": title, "body": body, "html_url": f"https://github.com/acme/app/pull/{number}",
            "state": state, "merged": merged, "draft": draft, "user": {"login": "dev1"},
            "head": {"ref": head}, "updated_at": "2026-12-08T10:00:00Z",
        },
    }


def mr_payload(iid=3, title="TAL-13 gitlab", state="opened", source="feature/y"):
    return {
        "project": {"path_with_namespace": "acme/app", "web_url": "https://gitlab.example.com/acme/app"},
        "user": {"name": "Dev Two"},
        "object_attributes": {"iid": iid, "title": title, "description": "", "state": state, "source_branch": source,
                               "url": f"https://gitlab.example.com/acme/app/-/merge_requests/{iid}",
                               "updated_at": "2026-12-08 10:00:00 UTC"},
    }
