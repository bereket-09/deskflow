# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import json
from unittest.mock import MagicMock, patch

import pytest
from django.db import transaction
from django.test import override_settings

from plane.db.models import Issue, IssueComment
from plane.realtime import publisher
from plane.realtime.signals import on_issue_activity_done
from plane.timetracking.models import WorkLog

from .conftest import client_for


@pytest.fixture
def redis_client():
    client = MagicMock()
    with patch("plane.settings.redis.redis_instance", return_value=client):
        yield client


def reset_queue(client):
    """The test transaction never commits, so callbacks queued by setup writes would linger; drop them."""
    from django.db import connection

    connection.run_on_commit.clear()
    publisher._local.pending = {}
    client.reset_mock()


def published(client):
    return [(c.args[0], json.loads(c.args[1])) for c in client.publish.call_args_list]


def auth_url(w, project=None):
    return f"/api/realtime/workspaces/{w['ws'].slug}/projects/{(project or w['project']).id}/auth/"


@override_settings(REALTIME_ENABLED=True)
def test_issue_update_publishes_once_per_commit(world, redis_client, django_capture_on_commit_callbacks):
    issue, project = world["issue"], world["project"]
    with django_capture_on_commit_callbacks(execute=True):
        issue.name = "Renamed"
        issue.save()
        issue.priority = "high"
        issue.save()
    events = published(redis_client)
    assert len(events) == 1
    channel, event = events[0]
    assert channel == f"plane:project:{project.id}"
    assert event["type"] == "issue.updated"
    assert event["issue_id"] == str(issue.id)
    assert event["project_id"] == str(project.id)
    assert {"actor_id", "at"} <= set(event)


@override_settings(REALTIME_ENABLED=True)
def test_creation_wins_over_update_and_kinds_are_merged(world, redis_client, django_capture_on_commit_callbacks):
    project, ws = world["project"], world["ws"]
    with django_capture_on_commit_callbacks(execute=True):
        issue = Issue.objects.create(name="New", project=project, workspace=ws)
        issue.name = "New 2"
        issue.save()
        IssueComment.objects.create(issue=issue, project=project, workspace=ws, comment_html="<p>x</p>")
    events = published(redis_client)
    assert len(events) == 1
    event = events[0][1]
    assert event["type"] == "issue.created"
    assert set(event["kinds"]) == {"issue.created", "issue.updated", "comment"}


@override_settings(REALTIME_ENABLED=True)
def test_two_issues_two_events(world, redis_client, django_capture_on_commit_callbacks):
    other = Issue.objects.create(name="Two", project=world["project"], workspace=world["ws"])
    reset_queue(redis_client)
    with django_capture_on_commit_callbacks(execute=True):
        for issue in (world["issue"], other):
            issue.name += "!"
            issue.save()
    assert {e["issue_id"] for _, e in published(redis_client)} == {str(world["issue"].id), str(other.id)}


@override_settings(REALTIME_ENABLED=True)
def test_worklog_event(world, redis_client, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        WorkLog.objects.create(
            issue=world["issue"], user=world["alice"], minutes=30, project=world["project"], workspace=world["ws"]
        )
    events = published(redis_client)
    assert [e["type"] for _, e in events] == ["worklog"]


@override_settings(REALTIME_ENABLED=True)
def test_soft_delete_publishes_deleted(world, redis_client, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        world["issue"].delete()
    assert [e["type"] for _, e in published(redis_client)] == ["issue.deleted"]


@override_settings(REALTIME_ENABLED=True)
def test_rollback_publishes_nothing_and_leaves_no_stale_state(world, redis_client, django_capture_on_commit_callbacks):
    issue = world["issue"]
    with django_capture_on_commit_callbacks(execute=True):
        try:
            with transaction.atomic():
                issue.name = "Rolled back"
                issue.save()
                raise RuntimeError("boom")
        except RuntimeError:
            pass
    assert published(redis_client) == []
    other = Issue.objects.create(name="Next", project=world["project"], workspace=world["ws"])
    reset_queue(redis_client)
    with django_capture_on_commit_callbacks(execute=True):
        other.name = "Next 2"
        other.save()
    assert [e["issue_id"] for _, e in published(redis_client)] == [str(other.id)]


def test_disabled_by_default_in_tests(world, redis_client, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        world["issue"].name = "Quiet"
        world["issue"].save()
    redis_client.publish.assert_not_called()


@override_settings(REALTIME_ENABLED=True)
def test_publish_failure_never_raises(world, django_capture_on_commit_callbacks):
    broken = MagicMock()
    broken.publish.side_effect = ConnectionError("redis down")
    with patch("plane.settings.redis.redis_instance", return_value=broken):
        with django_capture_on_commit_callbacks(execute=True):
            world["issue"].name = "Still saved"
            world["issue"].save()
    world["issue"].refresh_from_db()
    assert world["issue"].name == "Still saved"


@override_settings(REALTIME_ENABLED=True)
def test_issue_activity_task_postrun_publishes(world, redis_client):
    task = MagicMock()
    task.name = "plane.bgtasks.issue_activities_task.issue_activity"
    kwargs = {
        "type": "issue.activity.updated",
        "issue_id": str(world["issue"].id),
        "project_id": str(world["project"].id),
        "actor_id": str(world["alice"].id),
    }
    on_issue_activity_done(sender=task, kwargs=kwargs)
    (channel, event), = published(redis_client)
    assert channel == f"plane:project:{world['project'].id}"
    assert event["type"] == "issue.updated" and event["actor_id"] == str(world["alice"].id)
    # other tasks are ignored
    redis_client.reset_mock()
    other = MagicMock()
    other.name = "something.else"
    on_issue_activity_done(sender=other, kwargs=kwargs)
    redis_client.publish.assert_not_called()


def test_comment_activity_maps_to_comment():
    from plane.realtime.signals import _type_from_activity

    assert _type_from_activity("comment.activity.created") == "comment"
    assert _type_from_activity("issue.activity.deleted") == "issue.deleted"
    assert _type_from_activity(None) == "issue.updated"


# --- auth endpoint ---


def test_auth_ok_for_members_and_admins(world):
    for key in ("alice", "admin"):
        res = client_for(world[key]).get(auth_url(world))
        assert res.status_code == 200
        assert res.json() == {"project_id": str(world["project"].id), "user_id": str(world[key].id)}


def test_auth_404_for_guest_outsider_and_other_project(world):
    assert client_for(world["guest"]).get(auth_url(world)).status_code == 404
    assert client_for(world["outsider"]).get(auth_url(world)).status_code == 404
    assert client_for(world["alice"]).get(auth_url(world, world["other"])).status_code == 404


def test_auth_rejects_anonymous_and_wrong_workspace(world):
    from rest_framework.test import APIClient

    assert APIClient().get(auth_url(world)).status_code in (401, 403)
    url = f"/api/realtime/workspaces/nope/projects/{world['project'].id}/auth/"
    assert client_for(world["alice"]).get(url).status_code == 404


def test_publisher_disabled_flag_helper(settings):
    settings.REALTIME_ENABLED = False
    assert publisher.is_enabled() is False
    settings.REALTIME_ENABLED = True
    assert publisher.is_enabled() is True
