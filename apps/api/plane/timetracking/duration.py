# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Jira duration strings: "1w 2d 3h 30m". A day is 8 hours and a week is 5 days, as in Jira's defaults."""

import re

HOURS_PER_DAY = 8
DAYS_PER_WEEK = 5
UNIT_MINUTES = {"w": DAYS_PER_WEEK * HOURS_PER_DAY * 60, "d": HOURS_PER_DAY * 60, "h": 60, "m": 1}
TOKEN = re.compile(r"(\d+(?:[.,]\d+)?)\s*([wdhm])", re.I)


def parse_duration(value):
    """Return minutes for "2h 30m", "1.5h", "45m", "1d" or a bare number of minutes. None if it can't be read."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(round(value)) if value >= 0 else None
    text = str(value).strip().lower()
    if not text:
        return None
    if re.fullmatch(r"\d+", text):
        return int(text)
    pos, total = 0, 0.0
    for match in TOKEN.finditer(text):
        if text[pos : match.start()].strip():
            return None  # junk between tokens
        total += float(match.group(1).replace(",", ".")) * UNIT_MINUTES[match.group(2).lower()]
        pos = match.end()
    if pos == 0 or text[pos:].strip():
        return None
    return int(round(total))


def format_duration(minutes):
    """Minutes as Jira writes them: 1w 2d 3h 30m (zero parts left out)."""
    if minutes is None:
        return ""
    minutes = int(minutes)
    if minutes == 0:
        return "0m"
    parts = []
    for unit in ("w", "d", "h", "m"):
        size = UNIT_MINUTES[unit]
        if minutes >= size:
            parts.append(f"{minutes // size}{unit}")
            minutes %= size
    return " ".join(parts)
