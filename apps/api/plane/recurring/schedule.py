# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Schedule math for recurring rules. Pure functions: no database access."""

# Python imports
import calendar
from datetime import date, datetime, time, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MAX_LOOKAHEAD_DAYS = 800


def zone(name):
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def matches(rule, day):
    """True when the schedule has an occurrence on this local date (the start and end dates are not checked)."""
    freq = rule.frequency
    if freq == "daily":
        return True
    if freq == "weekly":
        return day.weekday() in (rule.weekdays or [])
    if freq == "monthly":
        last = calendar.monthrange(day.year, day.month)[1]
        return day.day == min(max(int(rule.month_day or 1), 1), last)
    if freq == "interval":
        step = max(int(rule.interval_days or 1), 1)
        return (day - rule.start_date).days % step == 0
    return False


def at(rule, day):
    """The aware UTC moment of the occurrence on a local date."""
    local = datetime.combine(day, rule.run_time if isinstance(rule.run_time, time) else time.fromisoformat(str(rule.run_time)), tzinfo=zone(rule.timezone))
    return local.astimezone(dt_timezone.utc)


def occurrences_after(rule, after, limit=1):
    """The next limit occurrences strictly after the aware datetime after, as (utc_datetime, local_date)."""
    out = []
    tz = zone(rule.timezone)
    day = max(after.astimezone(tz).date() - timedelta(days=1), rule.start_date)
    for _ in range(MAX_LOOKAHEAD_DAYS + limit * 400):
        if rule.end_date and day > rule.end_date:
            break
        if matches(rule, day):
            moment = at(rule, day)
            if moment > after:
                out.append((moment, day))
                if len(out) >= limit:
                    break
        day += timedelta(days=1)
    return out


def next_run(rule, after):
    found = occurrences_after(rule, after, 1)
    return found[0][0] if found else None


def describe(rule):
    """The schedule in plain words, e.g. "Every Monday and Thursday at 09:00"."""
    t = rule.run_time if isinstance(rule.run_time, time) else time.fromisoformat(str(rule.run_time))
    clock = t.strftime("%H:%M")
    if rule.frequency == "daily":
        text = f"Every day at {clock}"
    elif rule.frequency == "weekly":
        names = [DAYS[d] for d in sorted(set(rule.weekdays or [])) if 0 <= d <= 6]
        who = (", ".join(names[:-1]) + " and " + names[-1]) if len(names) > 1 else (names[0] if names else "week")
        text = f"Every {who} at {clock}"
    elif rule.frequency == "monthly":
        day = int(rule.month_day or 1)
        text = f"Monthly on the last day at {clock}" if day >= 31 else f"Monthly on day {day} at {clock}"
    else:
        n = int(rule.interval_days or 1)
        text = f"Every {n} days at {clock}" if n > 1 else f"Every day at {clock}"
    return text
