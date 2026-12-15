# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from datetime import datetime, timedelta, timezone as tz

import pytest
from django.core import mail

from plane.customreports.models import ReportSchedule, SavedReport
from plane.customreports.schedule import run_due_schedules
from plane.db.models import Issue

from .conftest import client_for, make_user

pytestmark = pytest.mark.django_db


def base(w):
    return f"/api/custom-reports/workspaces/{w['ws'].slug}"


@pytest.fixture
def report(world):
    w = world
    Issue.objects.create(name="Do the thing", project=w["project"], workspace=w["ws"], state=w["todo"], priority="high")
    Issue.objects.create(name="Done thing", project=w["project"], workspace=w["ws"], state=w["done"], priority="low")
    return SavedReport.objects.create(
        workspace=w["ws"], project=w["project"], owner=w["member"], name="Weekly status",
        config={"kind": "chart", "group_by": "state_group", "metric": "count", "chart": "bar"},
    )


def test_schedule_sends_to_chosen_members_once_per_day(world, report, settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    w = world
    placeholder = make_user("old@jira-import.invalid")
    from plane.db.models import ProjectMember, WorkspaceMember

    WorkspaceMember.objects.create(workspace=w["ws"], member=placeholder, role=15)
    ProjectMember.objects.create(project=w["project"], member=placeholder, role=15, workspace=w["ws"])
    c = client_for(w["member"])
    r = c.post(
        f"{base(w)}/reports/{report.id}/schedules/",
        {"frequency": "daily", "send_hour": 8, "recipients": [str(w["admin"].id), str(w["member"].id), str(placeholder.id)]},
        format="json",
    )
    assert r.status_code == 201, r.content
    now = datetime.now(tz.utc).replace(hour=12, minute=0)
    schedule = ReportSchedule.objects.get()
    # not yet 08:00 in the workspace time zone -> nothing is sent
    early = now.replace(hour=0, minute=0)
    assert run_due_schedules(early) == 0 and not mail.outbox
    assert run_due_schedules(now) == 1
    to = sorted(m.to[0] for m in mail.outbox)
    assert to == ["admin@rep.test", "member@rep.test"]  # the .invalid placeholder is skipped
    assert "Weekly status" in mail.outbox[0].subject and "Todo" in mail.outbox[0].body or "Unstarted" in mail.outbox[0].body
    schedule.refresh_from_db()
    assert schedule.last_sent_at and schedule.last_error == ""
    # a second run the same day sends nothing; the next day sends again
    assert run_due_schedules(now + timedelta(hours=2)) == 0
    assert run_due_schedules(now + timedelta(days=1)) == 1


def test_weekly_runs_only_on_its_weekday(world, report, settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    w = world
    now = datetime.now(tz.utc).replace(hour=12, minute=0)
    ReportSchedule.objects.create(
        report=report, workspace=w["ws"], created_by=w["member"], recipients=[str(w["admin"].id)],
        frequency="weekly", weekday=(now.weekday() + 1) % 7, send_hour=8,
    )
    assert run_due_schedules(now) == 0
    assert run_due_schedules(now + timedelta(days=1)) == 1
    assert len(mail.outbox) == 1


def test_schedule_permissions_and_validation(world, report):
    w = world
    url = f"{base(w)}/reports/{report.id}/schedules/"
    # outsider (not a project member) cannot see the report at all; a non-owner member cannot schedule it
    other = make_user("other@rep.test")
    assert client_for(other).post(url, {"recipients": [str(w["admin"].id)]}, format="json").status_code == 404
    owner = client_for(w["member"])
    assert owner.post(url, {"recipients": [str(other.id)]}, format="json").status_code == 400  # not a workspace member
    assert owner.post(url, {"recipients": []}, format="json").status_code == 400
    assert owner.post(url, {"recipients": [str(w["admin"].id)], "send_hour": 30}, format="json").status_code == 400
    assert owner.post(url, {"recipients": [str(w["admin"].id)], "frequency": "hourly"}, format="json").status_code == 400
    ok = owner.post(url, {"recipients": [str(w["admin"].id)], "frequency": "weekly", "weekday": 4}, format="json")
    sid = ok.json()["id"]
    # the workspace member who is not the owner cannot edit it; the owner can pause and delete
    assert client_for(w["outsider"]).patch(f"{base(w)}/report-schedules/{sid}/", {"is_active": False}, format="json").status_code in (403, 404)
    assert owner.patch(f"{base(w)}/report-schedules/{sid}/", {"is_active": False}, format="json").json()["is_active"] is False
    assert run_due_schedules() == 0  # paused
    assert owner.delete(f"{base(w)}/report-schedules/{sid}/").status_code == 204


def test_broken_report_is_recorded_not_raised(world, report, settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    w = world
    s = ReportSchedule.objects.create(report=report, workspace=w["ws"], created_by=w["member"], recipients=[str(w["admin"].id)])
    from unittest.mock import patch

    from plane.customreports.schedule import send_schedule

    with patch("plane.customreports.services.run_report", side_effect=ValueError("bad jql")):
        assert send_schedule(s) == 0
    s.refresh_from_db()
    assert s.last_error and s.last_sent_at
