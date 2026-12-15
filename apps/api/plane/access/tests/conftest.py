# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from rest_framework.test import APIClient

from plane.db.models import (
    Issue,
    IssueComment,
    Project,
    ProjectMember,
    State,
    User,
    Workspace,
    WorkspaceMember,
)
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
    """Two customer boards (CTM for Contoso, TAL for Fabrikam) and an internal one (SUP)."""
    admin = make_user("admin@northwind.test")
    staff = make_user("staff@northwind.test")
    ctm_cust = make_user("carol@contoso.test")
    ctm_cust2 = make_user("colin@contoso.test")
    tal_cust = make_user("tom@fabrikam.test")
    ws = Workspace.objects.create(name="Ops", owner=admin, slug="ops")
    for user, role in ((admin, 20), (staff, 15), (ctm_cust, 5), (ctm_cust2, 5), (tal_cust, 5)):
        WorkspaceMember.objects.create(workspace=ws, member=user, role=role)
    boards = {}
    for ident in ("CTM", "TAL", "SUP"):
        p = Project.objects.create(
            name=ident, identifier=ident, workspace=ws, guest_view_all_features=ident != "SUP", network=0
        )
        State.objects.create(name="Open", group="unstarted", project=p, workspace=ws, default=True)
        boards[ident] = p
    members = {
        "CTM": ((admin, 20), (staff, 15), (ctm_cust, 5), (ctm_cust2, 5)),
        "TAL": ((admin, 20), (staff, 15), (tal_cust, 5)),
        "SUP": ((admin, 20), (staff, 15)),
    }
    for ident, rows in members.items():
        for user, role in rows:
            ProjectMember.objects.create(project=boards[ident], member=user, role=role, workspace=ws)
    issues = {i: Issue.objects.create(name=f"{i} ticket", project=boards[i], workspace=ws) for i in boards}
    return {
        "ws": ws,
        "boards": boards,
        "issues": issues,
        "admin": admin,
        "staff": staff,
        "ctm": ctm_cust,
        "ctm2": ctm_cust2,
        "tal": tal_cust,
    }


def add_comment(w, issue_key, author, access, text="hello"):
    issue = w["issues"][issue_key]
    return IssueComment.objects.create(
        issue=issue,
        project=issue.project,
        workspace=w["ws"],
        actor=author,
        comment_html=f"<p>{text}</p>",
        access=access,
    )
