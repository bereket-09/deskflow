# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Regions and on-call: who is on shift right now, by region time zone and explicit on-call slots."""

from datetime import timedelta

import pytz
from django.utils import timezone

from plane.support.models import OnCallShift, Region, RegionMembership


def window_open(region: Region, now=None) -> bool:
    """True when `now` falls inside the region's daily shift window, read in the region's time zone."""
    now = now or timezone.now()
    try:
        tz = pytz.timezone(region.time_zone or "UTC")
    except pytz.UnknownTimeZoneError:
        tz = pytz.UTC
    local = now.astimezone(tz).time()
    start, end = region.shift_start, region.shift_end
    if start <= end:
        return start <= local < end
    return local >= start or local < end  # overnight window, e.g. 22:00-06:00


def active_members(region: Region, now=None):
    today = (now or timezone.now()).date()
    return [
        m
        for m in region.memberships.filter(starts_on__lte=today).select_related("user")
        if m.ends_on is None or m.ends_on >= today
    ]


def on_shift(workspace_id, now=None):
    """
    Returns None when the workspace has no regions (no restriction on assignment), otherwise
    {"on_shift": {user_id}, "on_call": {user_id}, "regions": {code: {...}}}.
    """
    now = now or timezone.now()
    regions = list(Region.objects.filter(workspace_id=workspace_id))
    if not regions:
        return None
    on, call, detail = set(), set(), {}
    for region in regions:
        open_now = window_open(region, now)
        members = active_members(region, now) if open_now else []
        slots = list(
            OnCallShift.objects.filter(region=region, starts_at__lte=now, ends_at__gt=now).select_related("user")
        )
        detail[region.code] = {
            "id": str(region.id),
            "name": region.name,
            "open": open_now,
            "members": [str(m.user_id) for m in members],
            "on_call": [str(s.user_id) for s in slots],
        }
        on.update(m.user_id for m in members)
        call.update(s.user_id for s in slots)
    return {"on_shift": on | call, "on_call": call, "regions": detail}


def set_region(workspace_id, user, region, level="l1", on=None):
    """Move a person to a region: close their open membership(s) and open a new one (history is kept)."""
    on = on or timezone.localdate()
    RegionMembership.objects.filter(region__workspace_id=workspace_id, user=user, ends_on__isnull=True).exclude(
        region=region
    ).update(ends_on=on - timedelta(days=1))
    row = RegionMembership.objects.filter(region=region, user=user, ends_on__isnull=True).first()
    if row is None:
        return RegionMembership.objects.create(region=region, user=user, level=level, starts_on=on)
    if row.level != level:
        row.level = level
        row.save(update_fields=["level", "updated_at"])
    return row


def generate_rotation(region, user_ids, start, weeks, hours=168):
    """Round-robin shifts of `hours` each, starting at `start`, for `weeks` * 168 / hours slots."""
    shifts = []
    slots = max(int(weeks * 168 / hours), 1)
    for i in range(slots):
        begins = start + timedelta(hours=hours * i)
        shifts.append(
            OnCallShift(
                region=region,
                user_id=user_ids[i % len(user_ids)],
                starts_at=begins,
                ends_at=begins + timedelta(hours=hours),
            )
        )
    return OnCallShift.objects.bulk_create(shifts)
