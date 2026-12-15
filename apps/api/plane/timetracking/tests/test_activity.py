# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import json

import pytest

from plane.db.models import IssueActivity

from .conftest import client_for, logs_url, time_url


def history(issue, field="worklog"):
    return list(IssueActivity.objects.filter(issue=issue, field=field).order_by("created_at"))


@pytest.mark.django_db
def test_logging_time_records_who_what_and_remaining(world):
    alice, issue = client_for(world["alice"]), world["issue"]
    alice.patch(time_url(world), {"original": "1d"}, format="json")
    r = alice.post(
        logs_url(world),
        {"time_spent": "2h", "started_at": "2026-12-04T09:00:00Z", "description": "Investigated DRA"},
        format="json",
    )
    assert r.status_code == 201
    (row,) = history(issue)
    assert row.verb == "created" and row.actor == world["alice"]
    payload = json.loads(row.new_value)
    assert payload["time"] == "2h" and payload["description"] == "Investigated DRA"
    assert payload["started_at"].startswith("2026-12-04") and payload["remaining"] == "6h"
    assert str(row.new_identifier) == r.data["log"]["id"]


@pytest.mark.django_db
def test_editing_and_deleting_a_log_are_recorded(world):
    alice, issue = client_for(world["alice"]), world["issue"]
    log_id = alice.post(logs_url(world), {"time_spent": "1h"}, format="json").data["log"]["id"]
    alice.patch(f"{logs_url(world)}{log_id}/", {"time_spent": "2h 30m"}, format="json")
    alice.patch(f"{logs_url(world)}{log_id}/", {"time_spent": "2h 30m"}, format="json")  # no change, no row
    client_for(world["admin"]).delete(f"{logs_url(world)}{log_id}/")
    created, edited, deleted = history(issue)
    assert (created.verb, edited.verb, deleted.verb) == ("created", "updated", "deleted")
    assert json.loads(edited.old_value)["time"] == "1h" and json.loads(edited.new_value)["time"] == "2h 30m"
    assert json.loads(deleted.old_value)["time"] == "2h 30m"
    assert deleted.actor == world["admin"]


@pytest.mark.django_db
def test_estimate_changes_are_recorded(world):
    alice, issue = client_for(world["alice"]), world["issue"]
    alice.patch(time_url(world), {"original": "1d"}, format="json")
    alice.patch(time_url(world), {"remaining": "3h"}, format="json")
    alice.patch(time_url(world), {"remaining": "3h"}, format="json")  # unchanged
    assert [(r.old_value, r.new_value) for r in history(issue, "original_estimate")] == [("", "1d")]
    assert [(r.old_value, r.new_value) for r in history(issue, "remaining_estimate")] == [("", "1d"), ("1d", "3h")]
