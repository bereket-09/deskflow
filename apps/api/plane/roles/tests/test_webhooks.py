# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Restricted work items never go out through webhooks (admin-configured outside URLs)."""

from unittest import mock

import pytest

from plane.bgtasks import webhook_task
from plane.db.models import IssueComment, Webhook
from plane.roles.models import ItemRestriction

pytestmark = pytest.mark.django_db


def fire(world, event, event_id):
    with mock.patch.object(webhook_task.webhook_send_task, "delay") as send:
        webhook_task.webhook_activity(
            event=event, verb="updated", field="name", old_value="a", new_value="b",
            actor_id=world["padmin"].id, slug=world["ws"].slug, current_site="http://localhost",
            event_id=event_id, old_identifier=None, new_identifier=None,
        )
    return send.call_count


def test_restricted_item_and_its_comments_are_not_sent(world):
    Webhook.objects.create(workspace=world["ws"], url="https://hooks.example.test/x", issue=True, issue_comment=True)
    issue = world["issue"]
    comment = IssueComment.objects.create(
        issue=issue, project=world["project"], workspace=world["ws"], comment_html="<p>hi</p>", actor=world["padmin"]
    )
    assert fire(world, "issue", issue.id) == 1
    assert fire(world, "issue_comment", comment.id) == 1
    ItemRestriction.objects.create(issue=issue, project=world["project"], workspace=world["ws"])
    assert fire(world, "issue", issue.id) == 0
    assert fire(world, "issue_comment", comment.id) == 0
