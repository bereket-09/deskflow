# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Contract tests for threaded replies on a published (customer portal) board.

A reply hangs under a public comment of the same work item, threads stay one level
deep, and internal comments cannot be replied to from the portal.
"""

from unittest import mock
from uuid import uuid4

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from plane.db.models import DeployBoard, Issue, IssueComment, Project, State, User

URL = "/api/public/anchor/{anchor}/issues/{issue_id}/comments/"


@pytest.fixture(autouse=True)
def _no_celery():
    with mock.patch("plane.space.views.issue.issue_activity") as task:
        yield task


def _issue(workspace, owner, identifier):
    project = Project.objects.create(name=identifier, identifier=identifier, workspace=workspace, created_by=owner)
    state = State.objects.create(name="Todo", project=project, workspace=workspace, group="backlog", default=True)
    issue = Issue.objects.create(name="Issue", workspace=workspace, project=project, state=state, created_by=owner)
    return project, issue


def _comment(issue, actor, access="EXTERNAL", parent=None):
    return IssueComment.objects.create(
        issue=issue,
        project=issue.project,
        workspace=issue.workspace,
        comment_html="<p>c</p>",
        access=access,
        actor=actor,
        parent=parent,
    )


@pytest.fixture
def board(workspace, create_user):
    project, issue = _issue(workspace, create_user, "PUB")
    _, other_issue = _issue(workspace, create_user, "OTH")
    deploy = DeployBoard.objects.create(
        workspace=workspace,
        project=project,
        entity_name="project",
        entity_identifier=project.id,
        is_comments_enabled=True,
    )
    unique = uuid4().hex[:8]
    customer = User.objects.create(email=f"cust-{unique}@jira-import.invalid", username=f"cust_{unique}")
    client = APIClient()
    client.force_authenticate(user=customer)
    return {"deploy": deploy, "issue": issue, "other_issue": other_issue, "owner": create_user, "client": client}


def _post(board, issue, parent):
    url = URL.format(anchor=board["deploy"].anchor, issue_id=issue.id)
    return board["client"].post(url, {"comment_html": "<p>reply</p>", "parent": str(parent.id)}, format="json")


@pytest.mark.contract
@pytest.mark.django_db
class TestPortalReplies:
    def test_reply_under_public_comment(self, board):
        root = _comment(board["issue"], board["owner"])
        response = _post(board, board["issue"], root)
        assert response.status_code == status.HTTP_201_CREATED
        assert str(response.data["parent"]) == str(root.id)

    def test_reply_to_reply_attaches_to_root(self, board):
        root = _comment(board["issue"], board["owner"])
        reply = _comment(board["issue"], board["owner"], parent=root)
        response = _post(board, board["issue"], reply)
        assert response.status_code == status.HTTP_201_CREATED
        assert str(response.data["parent"]) == str(root.id)

    def test_parent_on_another_issue_is_ignored(self, board):
        foreign = _comment(board["other_issue"], board["owner"])
        response = _post(board, board["issue"], foreign)
        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["parent"] is None

    def test_internal_parent_is_ignored(self, board):
        internal = _comment(board["issue"], board["owner"], access="INTERNAL")
        response = _post(board, board["issue"], internal)
        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["parent"] is None
