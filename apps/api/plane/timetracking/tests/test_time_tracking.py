# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.timetracking.duration import format_duration, parse_duration
from plane.timetracking.models import WorkLog

from .conftest import client_for, logs_url, time_url


@pytest.mark.parametrize(
    "text, minutes",
    [("2h 30m", 150), ("45m", 45), ("1d", 480), ("1w", 2400), ("1w 2d 3h 4m", 2400 + 960 + 184),
     ("1.5h", 90), ("1,5h", 90), ("90", 90), ("2H30M", 150), (" 3h ", 180)],
)
def test_parse_duration(text, minutes):
    assert parse_duration(text) == minutes


@pytest.mark.parametrize("text", ["", "abc", "2x", "2h junk", "h", "-1h"])
def test_parse_duration_rejects(text):
    assert parse_duration(text) is None


def test_format_duration():
    assert format_duration(150) == "2h 30m"
    assert format_duration(2400 + 480 + 60) == "1w 1d 1h"
    assert format_duration(0) == "0m"


@pytest.mark.django_db
def test_log_time_and_summary(world):
    alice = client_for(world["alice"])
    r = alice.patch(time_url(world), {"original": "1d"}, format="json")
    assert r.status_code == 200 and r.data["original_minutes"] == 480 and r.data["remaining_minutes"] == 480

    r = alice.post(logs_url(world), {"time_spent": "2h 30m", "description": "Investigated"}, format="json")
    assert r.status_code == 201
    assert r.data["log"]["minutes"] == 150 and r.data["log"]["duration"] == "2h 30m"
    s = r.data["summary"]
    assert s["spent_minutes"] == 150 and s["remaining_minutes"] == 330 and s["billable_minutes"] == 150

    r = alice.post(logs_url(world), {"time_spent": "1h", "billable": False, "remaining": "2h"}, format="json")
    s = r.data["summary"]
    assert s["spent_minutes"] == 210 and s["billable_minutes"] == 150 and s["remaining_minutes"] == 120

    # A stored remaining estimate goes down as time is logged, never below zero
    r = alice.post(logs_url(world), {"time_spent": "3h"}, format="json")
    assert r.data["summary"]["remaining_minutes"] == 0


@pytest.mark.django_db
@pytest.mark.parametrize("bad", ["", "0m", "soon", "37h"])
def test_log_time_rejects_bad_durations(world, bad):
    r = client_for(world["alice"]).post(logs_url(world), {"time_spent": bad}, format="json")
    assert r.status_code == 400
    assert WorkLog.objects.count() == 0


@pytest.mark.django_db
@pytest.mark.parametrize("who", ["outsider", "guest"])
def test_non_members_and_guests_get_404(world, who):
    client = client_for(world[who])
    assert client.get(logs_url(world)).status_code == 404
    assert client.post(logs_url(world), {"time_spent": "1h"}, format="json").status_code == 404
    assert client.get(time_url(world)).status_code == 404
    assert WorkLog.objects.count() == 0


@pytest.mark.django_db
def test_issue_must_belong_to_the_project_in_the_url(world):
    # A member of APP can't reach an issue of SEC by putting it under APP's URL
    url = logs_url(world, issue=world["secret"], project=world["project"])
    assert client_for(world["alice"]).get(url).status_code == 404


@pytest.mark.django_db
def test_only_author_or_project_admin_edits_an_entry(world):
    r = client_for(world["alice"]).post(logs_url(world), {"time_spent": "1h"}, format="json")
    entry = logs_url(world) + r.data["log"]["id"] + "/"
    assert client_for(world["bob"]).patch(entry, {"time_spent": "5h"}, format="json").status_code == 403
    assert client_for(world["bob"]).delete(entry).status_code == 403
    assert client_for(world["alice"]).patch(entry, {"time_spent": "2h"}, format="json").data["log"]["minutes"] == 120
    assert client_for(world["admin"]).delete(entry).status_code == 200
    assert WorkLog.objects.count() == 0


@pytest.mark.django_db
def test_timesheet_only_shows_visible_projects(world):
    client_for(world["alice"]).post(logs_url(world), {"time_spent": "2h"}, format="json")
    client_for(world["bob"]).post(logs_url(world), {"time_spent": "1h", "billable": False}, format="json")
    client_for(world["admin"]).post(logs_url(world, issue=world["secret"]), {"time_spent": "4h"}, format="json")
    url = f"/api/time/workspaces/{world['ws'].slug}/timesheet/"

    r = client_for(world["alice"]).get(url, {"group_by": "user"})
    assert r.status_code == 200
    assert r.data["total_minutes"] == 180 and r.data["billable_minutes"] == 120
    assert {e["issue_key"] for e in r.data["entries"]} == {"APP-1"}

    r = client_for(world["admin"]).get(url, {"group_by": "project"})
    assert r.data["total_minutes"] == 420
    assert [g["label"] for g in r.data["groups"]] == ["Secret", "Apps"]

    r = client_for(world["alice"]).get(url, {"billable": "true", "export": "csv"})
    lines = r.content.decode().strip().splitlines()
    assert len(lines) == 2 and lines[1].split(",")[6] == "2.00"

    assert client_for(world["guest"]).get(url).status_code == 404


@pytest.mark.django_db
def test_csv_neutralises_formulas(world):
    client_for(world["alice"]).post(logs_url(world), {"time_spent": "1h", "description": "=HYPERLINK(1)"}, format="json")
    r = client_for(world["alice"]).get(f"/api/time/workspaces/{world['ws'].slug}/timesheet/", {"export": "csv"})
    assert "'=HYPERLINK(1)" in r.content.decode()
