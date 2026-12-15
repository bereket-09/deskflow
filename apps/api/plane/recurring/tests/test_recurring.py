# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from datetime import date, datetime, time, timedelta, timezone as tz
from types import SimpleNamespace

import pytest

from plane.db.models import Issue, IssueActivity, IssueAssignee, IssueLabel
from plane.recurring import schedule, services
from plane.recurring.models import RecurringRule, RecurringRun

from .conftest import base_url, body, client_for


def rule(**kw):
    data = {"frequency": "weekly", "weekdays": [0], "month_day": 1, "interval_days": 1, "run_time": time(9, 0),
            "start_date": date(2026, 1, 1), "end_date": None, "timezone": "UTC"}
    data.update(kw)
    return SimpleNamespace(**data)


def days(r, after, n):
    return [d.isoformat() for _, d in schedule.occurrences_after(r, after, n)]


UTC_START = datetime(2026, 1, 1, tzinfo=tz.utc)


# ----------------------------------------------------------------------------- schedule math (no database)
def test_weekly_on_chosen_weekdays():
    r = rule(weekdays=[0, 3])  # Monday and Thursday
    assert days(r, UTC_START, 4) == ["2026-01-01", "2026-01-05", "2026-01-08", "2026-01-12"]
    assert schedule.describe(r) == "Every Monday and Thursday at 09:00"
    assert schedule.describe(rule(weekdays=[0, 2, 4])) == "Every Monday, Wednesday and Friday at 09:00"


def test_daily_and_every_n_days():
    assert days(rule(frequency="daily"), UTC_START, 3) == ["2026-01-01", "2026-01-02", "2026-01-03"]
    r = rule(frequency="interval", interval_days=3, start_date=date(2026, 1, 2))
    assert days(r, UTC_START, 3) == ["2026-01-02", "2026-01-05", "2026-01-08"]
    assert schedule.describe(r) == "Every 3 days at 09:00"


def test_monthly_uses_last_day_of_short_months():
    r = rule(frequency="monthly", month_day=31)
    assert days(r, UTC_START, 4) == ["2026-01-31", "2026-02-28", "2026-03-31", "2026-04-30"]
    leap = days(r, datetime(2028, 1, 31, 12, tzinfo=tz.utc), 2)
    assert leap == ["2028-02-29", "2028-03-31"]
    assert days(rule(frequency="monthly", month_day=15), UTC_START, 2) == ["2026-01-15", "2026-02-15"]
    assert schedule.describe(r) == "Monthly on the last day at 09:00"
    assert schedule.describe(rule(frequency="monthly", month_day=15)) == "Monthly on day 15 at 09:00"


def test_start_and_end_date_bound_the_schedule():
    r = rule(frequency="daily", start_date=date(2026, 3, 10), end_date=date(2026, 3, 12))
    assert days(r, UTC_START, 10) == ["2026-03-10", "2026-03-11", "2026-03-12"]
    assert schedule.next_run(r, datetime(2026, 3, 12, 10, tzinfo=tz.utc)) is None


def test_occurrences_follow_the_timezone():
    r = rule(frequency="daily", timezone="Asia/Tokyo", run_time=time(9, 0))
    first = schedule.occurrences_after(r, datetime(2025, 12, 31, 23, tzinfo=tz.utc), 1)[0][0]
    assert first == datetime(2026, 1, 1, 0, 0, tzinfo=tz.utc)  # 09:00 in Tokyo is 00:00 UTC


# ----------------------------------------------------------------------------- API and permissions
@pytest.mark.django_db
def test_crud_permissions_guests_and_strangers_get_404(world):
    url = base_url(world)
    for who in ("guest", "outsider"):
        c = client_for(world[who])
        assert c.get(url).status_code == 404
        assert c.post(url, body(world), format="json").status_code == 404
    member = client_for(world["member"])
    r = member.post(url, body(world), format="json")
    assert r.status_code == 201, r.data
    assert r.data["schedule_text"] == "Every Monday at 09:00"
    assert len(r.data["next_dates"]) == 5
    rid = r.data["id"]
    assert client_for(world["guest"]).get(base_url(world, f"rules/{rid}/")).status_code == 404
    assert client_for(world["guest"]).delete(base_url(world, f"rules/{rid}/")).status_code == 404
    r = client_for(world["admin"]).patch(base_url(world, f"rules/{rid}/"), {"is_enabled": False}, format="json")
    assert r.status_code == 200 and r.data["next_run_at"] is None
    assert client_for(world["admin"]).delete(base_url(world, f"rules/{rid}/")).status_code == 204
    assert RecurringRule.objects.count() == 0


@pytest.mark.django_db
def test_validation(world):
    c = client_for(world["admin"])
    for bad in ({"frequency": "yearly"}, {"weekdays": []}, {"weekdays": [7]}, {"timezone": "Mars/Base"},
                {"end_date": "2025-12-31"}, {"priority": "huge"}, {"assignee_ids": [str(world["guest"].id)]},
                {"title": ""}, {"run_time": "9am"}):
        assert c.post(base_url(world), body(world, **bad), format="json").status_code == 400, bad
    assert c.post(base_url(world), body(world, frequency="monthly", month_day=32), format="json").status_code == 400


@pytest.mark.django_db
def test_preview_of_unsaved_schedule(world):
    c = client_for(world["member"])
    r = c.post(base_url(world, "rules/preview/"), {"frequency": "daily", "run_time": "08:30", "start_date": "2999-01-01",
                                                    "timezone": "UTC"}, format="json")
    assert r.status_code == 200
    assert [d["date"] for d in r.data["next_dates"]][:2] == ["2999-01-01", "2999-01-02"]
    assert r.data["schedule_text"] == "Every day at 08:30"


# ----------------------------------------------------------------------------- creating items
def make_rule(world, **kw):
    r = client_for(world["admin"]).post(base_url(world), body(world, **kw), format="json")
    assert r.status_code == 201, r.data
    return RecurringRule.objects.get(pk=r.data["id"])


@pytest.mark.django_db
def test_run_now_creates_item_from_template_with_activity(world):
    rule_ = make_rule(world)
    r = client_for(world["member"]).post(base_url(world, f"rules/{rule_.id}/run/"))
    assert r.status_code == 201, r.data
    issue = Issue.objects.get(pk=r.data["issue_id"])
    assert issue.name == "Check backups" and issue.priority == "high" and issue.state_id == world["todo"].id
    assert issue.created_by_id == world["member"].id  # whoever clicked "Run now"
    assert list(IssueAssignee.objects.filter(issue=issue).values_list("assignee_id", flat=True)) == [world["member"].id]
    assert IssueLabel.objects.filter(issue=issue, label=world["label"]).exists()
    act = IssueActivity.objects.get(issue=issue, field="recurring")
    assert act.comment == "created by recurring rule Weekly backup check"
    # "Run now" never uses up the scheduled period
    assert client_for(world["member"]).post(base_url(world, f"rules/{rule_.id}/run/")).status_code == 201
    assert Issue.objects.filter(project=world["project"]).count() == 2


@pytest.mark.django_db
def test_due_rule_runs_once_per_period_even_when_run_twice(world):
    rule_ = make_rule(world, frequency="daily", start_date="2026-01-01")
    RecurringRule.objects.filter(pk=rule_.pk).update(next_run_at=datetime(2026, 1, 1, 9, 0, tzinfo=tz.utc))
    now = datetime(2026, 1, 1, 9, 2, tzinfo=tz.utc)
    assert services.run_due(now) == 1
    rule_.refresh_from_db()
    assert rule_.next_run_at == datetime(2026, 1, 2, 9, 0, tzinfo=tz.utc)
    assert Issue.objects.get(project=world["project"]).created_by_id == world["admin"].id  # the rule's creator
    # a second worker / a re-run finds nothing due
    assert services.run_due(now) == 0
    # even if next_run_at were reset (crash before advancing), the unique period blocks a duplicate
    RecurringRule.objects.filter(pk=rule_.pk).update(next_run_at=datetime(2026, 1, 1, 9, 0, tzinfo=tz.utc))
    assert services.run_due(now) == 0
    assert Issue.objects.filter(project=world["project"]).count() == 1
    assert RecurringRun.objects.filter(rule=rule_, period_key="2026-01-01").count() == 1


@pytest.mark.django_db
def test_downtime_creates_one_late_item_and_disabled_rules_do_not_run(world):
    rule_ = make_rule(world, frequency="daily", start_date="2026-01-01")
    RecurringRule.objects.filter(pk=rule_.pk).update(next_run_at=datetime(2026, 1, 1, 9, 0, tzinfo=tz.utc))
    assert services.run_due(datetime(2026, 1, 5, 12, 0, tzinfo=tz.utc)) == 1  # not one per missed day
    rule_.refresh_from_db()
    assert rule_.next_run_at == datetime(2026, 1, 6, 9, 0, tzinfo=tz.utc)
    RecurringRule.objects.filter(pk=rule_.pk).update(is_enabled=False, next_run_at=datetime(2026, 1, 1, tzinfo=tz.utc))
    assert services.run_due(datetime(2026, 2, 1, tzinfo=tz.utc)) == 0


@pytest.mark.django_db
def test_end_date_stops_the_rule(world):
    rule_ = make_rule(world, frequency="daily", start_date="2026-01-01", end_date="2026-01-01")
    RecurringRule.objects.filter(pk=rule_.pk).update(next_run_at=datetime(2026, 1, 1, 9, 0, tzinfo=tz.utc))
    assert services.run_due(datetime(2026, 1, 1, 9, 1, tzinfo=tz.utc)) == 1
    rule_.refresh_from_db()
    assert rule_.next_run_at is None
