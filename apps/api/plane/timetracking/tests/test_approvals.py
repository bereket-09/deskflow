# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# fork: timesheet approvals

import pytest

from plane.roles.models import Role, RoleAssignment
from plane.timetracking.models import WorkLog

from .conftest import client_for, logs_url


def review_url(w):
    return f"/api/time/workspaces/{w['ws'].slug}/timesheet/review/"


def log_time(w, who="alice", spent="1h"):
    r = client_for(w[who]).post(logs_url(w), {"time_spent": spent}, format="json")
    assert r.status_code == 201
    return r.data["log"]["id"]


@pytest.mark.django_db
def test_new_logs_are_pending(world):
    log_id = log_time(world)
    log = WorkLog.objects.get(id=log_id)
    assert log.status == "pending" and log.approved_by is None


@pytest.mark.django_db
def test_admin_approves(world):
    log_id = log_time(world)
    r = client_for(world["admin"]).post(review_url(world), {"action": "approve", "ids": [log_id]}, format="json")
    assert r.status_code == 200 and r.data["updated"] == 1
    log = WorkLog.objects.get(id=log_id)
    assert log.status == "approved" and log.approved_by_id == world["admin"].id and log.approved_at is not None


@pytest.mark.django_db
def test_reject_needs_a_note_and_keeps_it(world):
    log_id = log_time(world)
    admin = client_for(world["admin"])
    assert admin.post(review_url(world), {"action": "reject", "ids": [log_id]}, format="json").status_code == 400
    r = admin.post(review_url(world), {"action": "reject", "ids": [log_id], "note": "Wrong ticket"}, format="json")
    assert r.status_code == 200
    log = WorkLog.objects.get(id=log_id)
    assert log.status == "rejected" and log.rejection_note == "Wrong ticket"
    # The author sees it in the entry list
    entries = client_for(world["alice"]).get(logs_url(world)).data["results"]
    assert entries[0]["status"] == "rejected" and entries[0]["rejection_note"] == "Wrong ticket"
    # Editing a rejected entry sends it back to pending
    entry = logs_url(world) + log_id + "/"
    assert client_for(world["alice"]).patch(entry, {"time_spent": "2h"}, format="json").status_code == 200
    log.refresh_from_db()
    assert log.status == "pending" and log.rejection_note == ""


@pytest.mark.django_db
def test_bulk_approve_a_persons_week(world):
    ids = [log_time(world, spent=s) for s in ("1h", "2h", "3h")]
    log_time(world, who="bob")
    r = client_for(world["admin"]).post(
        review_url(world),
        {"action": "approve", "user_id": str(world["alice"].id), "from": "2000-01-01", "to": "2999-12-31"},
        format="json",
    )
    assert r.status_code == 200 and r.data["updated"] == 3
    assert WorkLog.objects.filter(id__in=ids, status="approved").count() == 3
    assert WorkLog.objects.get(user=world["bob"]).status == "pending"
    # By ids too
    bob_log = WorkLog.objects.get(user=world["bob"])
    r = client_for(world["admin"]).post(review_url(world), {"action": "approve", "ids": [str(bob_log.id)]}, format="json")
    assert r.data["updated"] == 1


@pytest.mark.django_db
def test_self_approval_refused(world):
    log_id = log_time(world, who="admin")
    r = client_for(world["admin"]).post(review_url(world), {"action": "approve", "ids": [log_id]}, format="json")
    assert r.status_code == 403
    assert WorkLog.objects.get(id=log_id).status == "pending"


@pytest.mark.django_db
def test_self_approval_refused_in_bulk_leaves_everything_pending(world):
    mine = log_time(world, who="admin")
    theirs = log_time(world)
    r = client_for(world["admin"]).post(review_url(world), {"action": "approve", "ids": [mine, theirs]}, format="json")
    assert r.status_code == 403
    assert WorkLog.objects.filter(status="approved").count() == 0


@pytest.mark.django_db
def test_non_approver_refused(world):
    log_id = log_time(world)
    for who in ("bob", "alice"):  # plain members hold no approve_time
        r = client_for(world[who]).post(review_url(world), {"action": "approve", "ids": [log_id]}, format="json")
        assert r.status_code == 403
    assert client_for(world["outsider"]).post(
        review_url(world), {"action": "approve", "ids": [log_id]}, format="json"
    ).status_code == 404
    assert WorkLog.objects.get(id=log_id).status == "pending"


@pytest.mark.django_db
def test_custom_role_with_approve_time_can_approve(world):
    log_id = log_time(world)
    role = Role.objects.create(workspace=world["ws"], name="Lead", base_role=15, permissions=["approve_time"])
    RoleAssignment.objects.create(project=world["project"], member=world["bob"], role=role)
    r = client_for(world["bob"]).post(review_url(world), {"action": "approve", "ids": [log_id]}, format="json")
    assert r.status_code == 200
    assert WorkLog.objects.get(id=log_id).status == "approved"


@pytest.mark.django_db
def test_approved_log_is_locked_until_reopened(world):
    log_id = log_time(world)
    entry = logs_url(world) + log_id + "/"
    admin = client_for(world["admin"])
    admin.post(review_url(world), {"action": "approve", "ids": [log_id]}, format="json")
    alice = client_for(world["alice"])
    assert alice.patch(entry, {"time_spent": "5h"}, format="json").status_code == 403
    assert alice.delete(entry).status_code == 403
    assert WorkLog.objects.get(id=log_id).minutes == 60
    # An approver reopens it, then the author can edit again
    assert admin.post(review_url(world), {"action": "reset", "ids": [log_id]}, format="json").status_code == 200
    assert WorkLog.objects.get(id=log_id).status == "pending"
    assert alice.patch(entry, {"time_spent": "5h"}, format="json").status_code == 200


@pytest.mark.django_db
def test_timesheet_filters_by_status_and_exports_it(world):
    a, b = log_time(world), log_time(world, spent="2h")
    client_for(world["admin"]).post(review_url(world), {"action": "approve", "ids": [a]}, format="json")
    url = f"/api/time/workspaces/{world['ws'].slug}/timesheet/"
    admin = client_for(world["admin"])
    got = admin.get(url, {"status": "approved"}).data
    assert [e["id"] for e in got["entries"]] == [a] and got["entries"][0]["status"] == "approved"
    assert [e["id"] for e in admin.get(url, {"status": "pending"}).data["entries"]] == [b]
    assert str(world["project"].id) in got["approver_projects"]
    assert admin.get(url, {"status": "bogus"}).status_code == 400
    csv_text = admin.get(url, {"export": "csv"}).content.decode()
    assert "Status" in csv_text.splitlines()[0] and "approved" in csv_text
