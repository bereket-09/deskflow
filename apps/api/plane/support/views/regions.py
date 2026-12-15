# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Regions (APAC / EMEA / LATAM), membership history and on-call shifts."""

from datetime import time

import pytz
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.response import Response

from plane.db.models import WorkspaceMember
from plane.support.models import OnCallShift, Region, RegionMembership
from plane.support.services.regions import active_members, generate_rotation, on_shift, set_region, window_open
from plane.support.views.base import ADMIN, SupportTeamView

LEVELS = ("l1", "l2", "l3")


def _name(u):
    return u.display_name or u.email


def region_payload(region, now=None):
    now = now or timezone.now()
    open_now = window_open(region, now)
    return {
        "id": str(region.id),
        "code": region.code,
        "name": region.name,
        "time_zone": region.time_zone,
        "shift_start": region.shift_start.strftime("%H:%M"),
        "shift_end": region.shift_end.strftime("%H:%M"),
        "is_open": open_now,
        "members": [
            {"user": str(m.user_id), "name": _name(m.user), "level": m.level, "since": m.starts_on}
            for m in active_members(region, now)
        ],
        "history": [
            {"user": str(m.user_id), "name": _name(m.user), "level": m.level, "from": m.starts_on, "to": m.ends_on}
            for m in region.memberships.select_related("user").order_by("-starts_on")[:30]
            if m.ends_on is not None
        ],
        "shifts": [
            {"id": str(s.id), "user": str(s.user_id), "name": _name(s.user), "starts_at": s.starts_at, "ends_at": s.ends_at}
            for s in region.shifts.filter(ends_at__gte=now).select_related("user")[:20]
        ],
    }


def _parse_time(value, default):
    if not value:
        return default
    try:
        h, m = str(value).split(":")[:2]
        return time(int(h), int(m))
    except (ValueError, TypeError):
        raise ValueError("Use HH:MM")


class RegionListView(SupportTeamView):
    write_role = ADMIN

    def get(self, request, slug):
        regions = Region.objects.filter(workspace=self.workspace)
        return Response([region_payload(r) for r in regions])

    def post(self, request, slug):
        code = str(request.data.get("code", "")).strip().upper()[:16]
        name = str(request.data.get("name", "")).strip()[:64] or code
        tz = str(request.data.get("time_zone", "UTC"))
        if not code:
            return Response({"code": ["Required"]}, status=status.HTTP_400_BAD_REQUEST)
        if tz not in pytz.all_timezones_set:
            return Response({"time_zone": ["Unknown time zone"]}, status=status.HTTP_400_BAD_REQUEST)
        if Region.objects.filter(workspace=self.workspace, code=code).exists():
            return Response({"code": ["Already exists"]}, status=status.HTTP_400_BAD_REQUEST)
        try:
            start = _parse_time(request.data.get("shift_start"), time(8, 0))
            end = _parse_time(request.data.get("shift_end"), time(20, 0))
        except ValueError as e:
            return Response({"shift_start": [str(e)]}, status=status.HTTP_400_BAD_REQUEST)
        region = Region.objects.create(
            workspace=self.workspace, code=code, name=name, time_zone=tz, shift_start=start, shift_end=end
        )
        return Response(region_payload(region), status=status.HTTP_201_CREATED)


class RegionDetailView(SupportTeamView):
    write_role = ADMIN

    def _get(self, pk):
        return Region.objects.filter(workspace=self.workspace, pk=pk).first()

    def patch(self, request, slug, pk):
        region = self._get(pk)
        if region is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        if "name" in request.data:
            region.name = str(request.data["name"]).strip()[:64] or region.name
        if "time_zone" in request.data:
            if request.data["time_zone"] not in pytz.all_timezones_set:
                return Response({"time_zone": ["Unknown time zone"]}, status=status.HTTP_400_BAD_REQUEST)
            region.time_zone = request.data["time_zone"]
        try:
            if "shift_start" in request.data:
                region.shift_start = _parse_time(request.data["shift_start"], region.shift_start)
            if "shift_end" in request.data:
                region.shift_end = _parse_time(request.data["shift_end"], region.shift_end)
        except ValueError as e:
            return Response({"shift_start": [str(e)]}, status=status.HTTP_400_BAD_REQUEST)
        region.save()
        return Response(region_payload(region))

    def delete(self, request, slug, pk):
        region = self._get(pk)
        if region is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        region.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class RegionMemberView(SupportTeamView):
    """POST moves a person into the region (closing their previous region); DELETE takes them out."""

    write_role = ADMIN

    def _region(self, pk):
        return Region.objects.filter(workspace=self.workspace, pk=pk).first()

    def post(self, request, slug, pk):
        region = self._region(pk)
        level = str(request.data.get("level", "l1")).lower()
        if region is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        if level not in LEVELS:
            return Response({"level": ["Use l1, l2 or l3"]}, status=status.HTTP_400_BAD_REQUEST)
        member = WorkspaceMember.objects.filter(
            workspace=self.workspace, member_id=request.data.get("user"), is_active=True, role__gte=15
        ).select_related("member").first()
        if member is None:
            return Response({"user": ["Not a member of this workspace"]}, status=status.HTTP_400_BAD_REQUEST)
        set_region(self.workspace.id, member.member, region, level)
        return Response(region_payload(region), status=status.HTTP_201_CREATED)

    def delete(self, request, slug, pk):
        region = self._region(pk)
        if region is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        RegionMembership.objects.filter(
            region=region, user_id=request.query_params.get("user"), ends_on__isnull=True
        ).update(ends_on=timezone.localdate())
        return Response(region_payload(region))


class OnCallShiftView(SupportTeamView):
    write_role = ADMIN

    def post(self, request, slug, pk):
        region = Region.objects.filter(workspace=self.workspace, pk=pk).first()
        if region is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        start, end = parse_datetime(str(request.data.get("starts_at", ""))), parse_datetime(str(request.data.get("ends_at", "")))
        if not start or not end or end <= start:
            return Response({"starts_at": ["Give a start before the end"]}, status=status.HTTP_400_BAD_REQUEST)
        if timezone.is_naive(start):
            start = timezone.make_aware(start, pytz.UTC)
        if timezone.is_naive(end):
            end = timezone.make_aware(end, pytz.UTC)
        if not WorkspaceMember.objects.filter(
            workspace=self.workspace, member_id=request.data.get("user"), is_active=True, role__gte=15
        ).exists():
            return Response({"user": ["Not a member of this workspace"]}, status=status.HTTP_400_BAD_REQUEST)
        OnCallShift.objects.create(
            region=region, user_id=request.data["user"], starts_at=start, ends_at=end,
            note=str(request.data.get("note", ""))[:255],
        )
        return Response(region_payload(region), status=status.HTTP_201_CREATED)

    def delete(self, request, slug, pk):
        shift = OnCallShift.objects.filter(region__workspace=self.workspace, pk=pk).first()
        if shift is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        shift.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class RotationView(SupportTeamView):
    """Fill the next weeks with round-robin weekly (or shorter) on-call slots."""

    write_role = ADMIN

    def post(self, request, slug, pk):
        region = Region.objects.filter(workspace=self.workspace, pk=pk).first()
        if region is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        users = request.data.get("users") or []
        try:
            weeks = int(request.data.get("weeks", 4))
            hours = int(request.data.get("hours", 168))
        except (TypeError, ValueError):
            return Response({"weeks": ["Must be a number"]}, status=status.HTTP_400_BAD_REQUEST)
        valid = set(
            str(i)
            for i in WorkspaceMember.objects.filter(
                workspace=self.workspace, member_id__in=users, is_active=True, role__gte=15
            ).values_list("member_id", flat=True)
        ) if isinstance(users, list) and users else set()
        users = [u for u in users if str(u) in valid]
        if not users or not 1 <= weeks <= 26 or not 1 <= hours <= 168:
            return Response({"error": "Pick members, 1-26 weeks and 1-168 hours"}, status=status.HTTP_400_BAD_REQUEST)
        start = parse_datetime(str(request.data.get("start", ""))) or timezone.now()
        if timezone.is_naive(start):
            start = timezone.make_aware(start, pytz.UTC)
        generate_rotation(region, users, start, weeks, hours)
        return Response(region_payload(region), status=status.HTTP_201_CREATED)


class OnShiftNowView(SupportTeamView):
    """Who is on shift and on call right now."""

    def get(self, request, slug):
        info = on_shift(self.workspace.id)
        if info is None:
            return Response({"configured": False, "regions": []})
        names = {
            str(m.member_id): _name(m.member)
            for m in WorkspaceMember.objects.filter(workspace=self.workspace, is_active=True).select_related("member")
        }
        return Response(
            {
                "configured": True,
                "regions": [
                    {
                        "code": code,
                        "name": d["name"],
                        "open": d["open"],
                        "on_shift": [{"user": u, "name": names.get(u, "")} for u in d["members"]],
                        "on_call": [{"user": u, "name": names.get(u, "")} for u in d["on_call"]],
                    }
                    for code, d in info["regions"].items()
                ],
            }
        )
