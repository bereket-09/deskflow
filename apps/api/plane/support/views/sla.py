# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""SLA configuration (calendars, policies) and escalation."""

# Python imports
from datetime import date, time

# Django imports
from django.db import transaction

# Third party imports
from rest_framework import status
from rest_framework.response import Response

# Module imports
from plane.db.models import Issue, IssueComment, IssueRelation, Project, State
from plane.support.models import (
    ESCALATION_ORDER,
    SLA_PRIORITIES,
    SLACalendar,
    SLAHoliday,
    SLAPolicy,
    SLATarget,
    SupportDesk,
    SupportTicket,
    TicketEscalation,
)
from plane.support.services.sla import _zone, refresh_sla
from plane.support.views.base import ADMIN, SupportTeamView
from plane.support.views.team import ticket_queryset


def _parse_time(value, default):
    if not value:
        return default
    try:
        hour, minute = str(value).split(":")[:2]
        return time(int(hour), int(minute))
    except (ValueError, TypeError):
        return None


def calendar_payload(cal):
    return {
        "id": str(cal.id),
        "name": cal.name,
        "time_zone": cal.time_zone,
        "is_24x7": cal.is_24x7,
        "business_days": cal.business_days,
        "start_time": cal.start_time.strftime("%H:%M") if hasattr(cal.start_time, "strftime") else str(cal.start_time)[:5],
        "end_time": cal.end_time.strftime("%H:%M") if hasattr(cal.end_time, "strftime") else str(cal.end_time)[:5],
        "holidays": [{"date": h.date.isoformat(), "name": h.name} for h in cal.holidays.filter(deleted_at__isnull=True)],
    }


def apply_calendar(cal, data):
    """Validate and write calendar fields; returns an error dict or None."""
    if "name" in data:
        if not str(data["name"]).strip():
            return {"name": ["Required"]}
        cal.name = str(data["name"]).strip()[:255]
    if "time_zone" in data:
        try:
            from zoneinfo import ZoneInfo

            ZoneInfo(data["time_zone"])
        except Exception:
            return {"time_zone": ["Unknown time zone"]}
        cal.time_zone = data["time_zone"]
    if "is_24x7" in data:
        cal.is_24x7 = bool(data["is_24x7"])
    if "business_days" in data:
        days = data["business_days"]
        if not isinstance(days, list) or any(not isinstance(d, int) or d < 0 or d > 6 for d in days):
            return {"business_days": ["Use 0 (Monday) to 6 (Sunday)"]}
        cal.business_days = sorted(set(days))
    for field in ("start_time", "end_time"):
        if field in data:
            parsed = _parse_time(data[field], None)
            if parsed is None:
                return {field: ["Use HH:MM"]}
            setattr(cal, field, parsed)
    if not cal.is_24x7 and isinstance(cal.start_time, time) and isinstance(cal.end_time, time):
        if cal.end_time <= cal.start_time:
            return {"end_time": ["Must be after the start time"]}
    return None


def write_holidays(cal, holidays):
    cleaned = []
    for item in holidays:
        try:
            cleaned.append((date.fromisoformat(item["date"]), str(item.get("name", ""))[:255]))
        except (KeyError, ValueError, TypeError):
            return {"holidays": ["Each holiday needs a date as YYYY-MM-DD"]}
    cal.holidays.all().delete()
    for d, name in cleaned:
        SLAHoliday.objects.create(calendar=cal, date=d, name=name)
    return None


class CalendarListView(SupportTeamView):
    write_role = ADMIN

    def get(self, request, slug):
        cals = SLACalendar.objects.filter(workspace=self.workspace).prefetch_related("holidays")
        return Response([calendar_payload(c) for c in cals])

    @transaction.atomic
    def post(self, request, slug):
        cal = SLACalendar(workspace=self.workspace, business_days=[0, 1, 2, 3, 4], start_time=time(9), end_time=time(17))
        error = apply_calendar(cal, request.data)
        if error or not request.data.get("name"):
            return Response(error or {"name": ["Required"]}, status=status.HTTP_400_BAD_REQUEST)
        cal.save()
        error = write_holidays(cal, request.data.get("holidays", []))
        if error:
            transaction.set_rollback(True)
            return Response(error, status=status.HTTP_400_BAD_REQUEST)
        return Response(calendar_payload(cal), status=status.HTTP_201_CREATED)


class CalendarDetailView(SupportTeamView):
    write_role = ADMIN

    @transaction.atomic
    def patch(self, request, slug, pk):
        cal = SLACalendar.objects.filter(workspace=self.workspace, pk=pk).first()
        if cal is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        error = apply_calendar(cal, request.data)
        if error:
            return Response(error, status=status.HTTP_400_BAD_REQUEST)
        cal.save()
        if "holidays" in request.data:
            error = write_holidays(cal, request.data["holidays"])
            if error:
                transaction.set_rollback(True)
                return Response(error, status=status.HTTP_400_BAD_REQUEST)
        return Response(calendar_payload(cal))

    def delete(self, request, slug, pk):
        cal = SLACalendar.objects.filter(workspace=self.workspace, pk=pk).first()
        if cal is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        if cal.policies.filter(deleted_at__isnull=True).exists():
            return Response({"error": "A policy uses this calendar"}, status=status.HTTP_400_BAD_REQUEST)
        cal.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def policy_payload(policy):
    return {
        "id": str(policy.id),
        "name": policy.name,
        "desk": str(policy.desk_id) if policy.desk_id else None,
        "calendar": str(policy.calendar_id),
        "is_active": policy.is_active,
        "pause_state_ids": [str(s) for s in policy.pause_state_ids],
        "warn_at_percent": policy.warn_at_percent,
        "targets": [
            {
                "priority": t.priority,
                "tier": t.tier,
                "first_response_minutes": t.first_response_minutes,
                "resolution_minutes": t.resolution_minutes,
            }
            for t in policy.targets.filter(deleted_at__isnull=True).order_by("priority", "tier")
        ],
    }


def write_targets(policy, targets):
    seen, rows = set(), []
    for t in targets:
        try:
            priority, tier = t["priority"], t.get("tier", "") or ""
            fr, res = int(t["first_response_minutes"]), int(t["resolution_minutes"])
        except (KeyError, ValueError, TypeError):
            return {"targets": ["Each target needs priority, first_response_minutes and resolution_minutes"]}
        if priority not in SLA_PRIORITIES or tier not in ("", "standard", "premium", "enterprise"):
            return {"targets": ["Unknown priority or tier"]}
        if fr <= 0 or res <= 0 or res < fr:
            return {"targets": ["Targets must be positive and resolution must not be shorter than first response"]}
        if (priority, tier) in seen:
            return {"targets": [f"Duplicate target for {priority} {tier}".strip()]}
        seen.add((priority, tier))
        rows.append(SLATarget(policy=policy, priority=priority, tier=tier, first_response_minutes=fr, resolution_minutes=res))
    policy.targets.all().delete()
    SLATarget.objects.bulk_create(rows)
    return None


def save_policy(view, policy, data):
    if "name" in data:
        policy.name = str(data["name"]).strip()[:255]
    if not policy.name:
        return {"name": ["Required"]}
    if "calendar" in data:
        cal = SLACalendar.objects.filter(workspace=view.workspace, pk=data["calendar"]).first()
        if cal is None:
            return {"calendar": ["Calendar not found"]}
        policy.calendar = cal
    if policy.calendar_id is None:
        return {"calendar": ["Required"]}
    if "desk" in data:
        if data["desk"]:
            desk = SupportDesk.objects.filter(workspace=view.workspace, pk=data["desk"]).first()
            if desk is None:
                return {"desk": ["Desk not found"]}
            policy.desk = desk
        else:
            policy.desk = None
    for field in ("is_active",):
        if field in data:
            setattr(policy, field, bool(data[field]))
    if "warn_at_percent" in data:
        try:
            pct = int(data["warn_at_percent"])
        except (TypeError, ValueError):
            pct = 0
        if not 1 <= pct <= 100:
            return {"warn_at_percent": ["Use 1 to 100"]}
        policy.warn_at_percent = pct
    if "pause_state_ids" in data:
        ids = data["pause_state_ids"]
        valid = set(
            str(i)
            for i in State.objects.filter(workspace=view.workspace, pk__in=ids).values_list("id", flat=True)
        ) if isinstance(ids, list) and ids else set()
        if isinstance(ids, list) and set(map(str, ids)) != valid:
            return {"pause_state_ids": ["Unknown state"]}
        policy.pause_state_ids = list(valid)
    return None


class PolicyListView(SupportTeamView):
    write_role = ADMIN

    def get(self, request, slug):
        policies = SLAPolicy.objects.filter(workspace=self.workspace).prefetch_related("targets")
        return Response([policy_payload(p) for p in policies])

    @transaction.atomic
    def post(self, request, slug):
        policy = SLAPolicy(workspace=self.workspace)
        error = save_policy(self, policy, request.data)
        if error:
            return Response(error, status=status.HTTP_400_BAD_REQUEST)
        policy.save()
        error = write_targets(policy, request.data.get("targets", []))
        if error:
            transaction.set_rollback(True)
            return Response(error, status=status.HTTP_400_BAD_REQUEST)
        return Response(policy_payload(policy), status=status.HTTP_201_CREATED)


class PolicyDetailView(SupportTeamView):
    write_role = ADMIN

    @transaction.atomic
    def patch(self, request, slug, pk):
        policy = SLAPolicy.objects.filter(workspace=self.workspace, pk=pk).first()
        if policy is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        error = save_policy(self, policy, request.data)
        if error:
            return Response(error, status=status.HTTP_400_BAD_REQUEST)
        policy.save()
        if "targets" in request.data:
            error = write_targets(policy, request.data["targets"])
            if error:
                transaction.set_rollback(True)
                return Response(error, status=status.HTTP_400_BAD_REQUEST)
        return Response(policy_payload(policy))

    def delete(self, request, slug, pk):
        policy = SLAPolicy.objects.filter(workspace=self.workspace, pk=pk).first()
        if policy is not None:
            policy.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


DEFAULT_TARGETS = {
    # priority: (first response, resolution) in minutes
    "urgent": (15, 4 * 60),
    "high": (60, 8 * 60),
    "medium": (4 * 60, 24 * 60),
    "low": (8 * 60, 72 * 60),
}


def create_default_policy(workspace):
    """A business-hours and a 24/7 calendar plus a standard policy; premium and enterprise get half the time."""
    cal = SLACalendar.objects.create(
        workspace=workspace, name="Business hours", time_zone="UTC", business_days=[0, 1, 2, 3, 4],
        start_time=time(9), end_time=time(17),
    )
    SLACalendar.objects.create(workspace=workspace, name="24/7", is_24x7=True, business_days=[0, 1, 2, 3, 4, 5, 6])
    policy = SLAPolicy.objects.create(workspace=workspace, name="Standard support", calendar=cal)
    rows = []
    for priority, (fr, res) in DEFAULT_TARGETS.items():
        rows.append(SLATarget(policy=policy, priority=priority, tier="", first_response_minutes=fr, resolution_minutes=res))
        for tier in ("premium", "enterprise"):
            rows.append(
                SLATarget(
                    policy=policy, priority=priority, tier=tier,
                    first_response_minutes=max(fr // 2, 5), resolution_minutes=max(res // 2, 15),
                )
            )
    SLATarget.objects.bulk_create(rows)
    return policy


class DefaultsView(SupportTeamView):
    """One click to a working setup: a 24/7 and a business-hours calendar and a standard policy."""

    write_role = ADMIN

    @transaction.atomic
    def post(self, request, slug):
        return Response(policy_payload(create_default_policy(self.workspace)), status=status.HTTP_201_CREATED)


# ---------------------------------------------------------------- escalation


def escalation_payload(e):
    return {
        "id": str(e.id),
        "from_level": e.from_level,
        "to_level": e.to_level,
        "reason": e.reason,
        "escalated_by": str(e.escalated_by_id) if e.escalated_by_id else None,
        "escalated_by_name": (e.escalated_by.display_name or e.escalated_by.email) if e.escalated_by else None,
        "dev_issue": str(e.dev_issue_id) if e.dev_issue_id else None,
        "dev_issue_key": f"{e.dev_issue.project.identifier}-{e.dev_issue.sequence_id}" if e.dev_issue else None,
        "created_at": e.created_at,
    }


class TicketEscalateView(SupportTeamView):
    """POST /tickets/<id>/escalate/ {level, reason, dev_issue | dev_project + dev_name}; GET lists the history."""

    def get(self, request, slug, pk):
        ticket = ticket_queryset(self.workspace).filter(pk=pk).first()
        if ticket is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        rows = ticket.escalations.select_related("escalated_by", "dev_issue__project")
        return Response({"level": ticket.escalation_level, "history": [escalation_payload(e) for e in rows]})

    @transaction.atomic
    def post(self, request, slug, pk):
        ticket = ticket_queryset(self.workspace).filter(pk=pk).first()
        if ticket is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        level = request.data.get("level")
        if level not in ESCALATION_ORDER:
            return Response({"level": ["Use l1, l2, l3 or engineering"]}, status=status.HTTP_400_BAD_REQUEST)
        if level == ticket.escalation_level:
            return Response({"level": ["The ticket is already at this level"]}, status=status.HTTP_400_BAD_REQUEST)
        reason = str(request.data.get("reason", "")).strip()
        if ESCALATION_ORDER.index(level) > ESCALATION_ORDER.index(ticket.escalation_level) and not reason:
            return Response({"reason": ["Say why you are escalating"]}, status=status.HTTP_400_BAD_REQUEST)

        dev_issue = None
        if level == "engineering":
            if request.data.get("dev_issue"):
                dev_issue = Issue.objects.filter(workspace=self.workspace, pk=request.data["dev_issue"]).first()
                if dev_issue is None or dev_issue.project_id == ticket.issue.project_id:
                    return Response({"dev_issue": ["Pick a work item in a development project"]}, status=400)
            elif request.data.get("dev_project"):
                project = Project.objects.filter(workspace=self.workspace, pk=request.data["dev_project"]).first()
                if project is None or project.id == ticket.issue.project_id:
                    return Response({"dev_project": ["Pick a development project"]}, status=400)
                dev_issue = Issue(
                    name=str(request.data.get("dev_name") or ticket.issue.name)[:255],
                    description_html=f"<p>Escalated from support ticket {ticket.issue.project.identifier}-"
                    f"{ticket.issue.sequence_id}.</p><p>{_escape(reason)}</p>",
                    priority=ticket.issue.priority,
                    project=project,
                )
                dev_issue.save(created_by_id=request.user.id)
            if dev_issue is not None:
                IssueRelation.objects.get_or_create(
                    issue=ticket.issue,
                    related_issue=dev_issue,
                    relation_type="relates_to",
                    defaults={"project_id": ticket.issue.project_id, "workspace_id": self.workspace.id},
                )
        previous = ticket.escalation_level
        row = TicketEscalation.objects.create(
            ticket=ticket,
            from_level=previous,
            to_level=level,
            reason=reason,
            escalated_by=request.user,
            dev_issue=dev_issue,
        )
        ticket.escalation_level = level
        ticket.save(update_fields=["escalation_level", "updated_at"])
        # Internal note, so the move shows in the work item's own history.
        note = f"Escalated {previous.upper()} to {level.upper()}" + (f": {_escape(reason)}" if reason else "")
        comment = IssueComment(
            issue=ticket.issue,
            project_id=ticket.issue.project_id,
            workspace_id=ticket.issue.workspace_id,
            comment_html=f"<p>{note}</p>",
            access="INTERNAL",
            actor=request.user,
        )
        comment.save(created_by_id=request.user.id)
        row = TicketEscalation.objects.select_related("escalated_by", "dev_issue__project").get(pk=row.pk)
        return Response(
            {"level": level, "escalation": escalation_payload(row)}, status=status.HTTP_201_CREATED
        )


def _escape(text):
    from html import escape

    return escape(text or "")


class TicketSLARefreshView(SupportTeamView):
    def post(self, request, slug, pk):
        ticket = ticket_queryset(self.workspace).filter(pk=pk).first()
        if ticket is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        refresh_sla(ticket)
        from plane.support.serializers import SupportTicketSerializer

        return Response(SupportTicketSerializer(ticket_queryset(self.workspace).get(pk=pk)).data)


class IssueSLAListView(SupportTeamView):
    """GET /sla/issues/?project=<id>: compact SLA state per work item, for list rows of a support project."""

    def get(self, request, slug):
        from plane.support.services.sla import sla_payload

        qs = ticket_queryset(self.workspace).filter(
            issue__project_id=request.query_params.get("project"), issue__archived_at__isnull=True
        ).exclude(issue__state__group__in=("completed", "cancelled"))
        out = {}
        for t in qs[:500]:
            payload = sla_payload(t)
            if payload:
                out[str(t.issue_id)] = payload
        return Response(out)
