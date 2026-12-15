# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Support dashboards, the per-client monthly SLA report and the shift handover."""

# Python imports
import csv
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone as dt_timezone

# Django imports
from django.http import HttpResponse
from django.utils import timezone

# Third party imports
from rest_framework import status
from rest_framework.response import Response

# Module imports
from plane.db.models import ProjectMember
from plane.support.models import Customer, HandoverNote, SupportDesk
from plane.support.views.base import SupportTeamView
from plane.support.views.team import CLOSED_GROUPS, PRIORITY_ORDER, sla_q_breach_soon, sla_q_breached, ticket_queryset

P_LABEL = {"urgent": "P1", "high": "P2", "medium": "P3", "low": "P4", "none": "Unset"}


def _avg(values):
    values = [v for v in values if v is not None]
    return round(sum(values) / len(values), 1) if values else None


def _pct(part, whole):
    return round(100 * part / whole, 1) if whole else None


def sla_stats(tickets):
    """Compliance and response times for a list of tickets that carry an SLA row."""
    fr_done = fr_met = res_done = res_met = 0
    fr_times, res_times = [], []
    resolved = reopened = 0
    for t in tickets:
        sla = getattr(t, "sla", None)
        if sla is None:
            continue
        if sla.first_response_target is not None:
            responded = t.first_response_at is not None
            if responded or sla.first_response_breached_at:
                fr_done += 1
                fr_met += 0 if sla.first_response_breached_at else 1
            if responded:
                fr_times.append(sla.first_response_minutes_used)
        if sla.resolution_target is not None:
            if sla.resolved_at or sla.resolution_breached_at:
                res_done += 1
                res_met += 0 if sla.resolution_breached_at else 1
            if sla.resolved_at:
                res_times.append(sla.resolution_minutes_used)
        if sla.resolved_at or sla.reopen_count:
            resolved += 1
            reopened += 1 if sla.reopen_count else 0
    return {
        "first_response_compliance": _pct(fr_met, fr_done),
        "resolution_compliance": _pct(res_met, res_done),
        "avg_first_response_minutes": _avg(fr_times),
        "avg_resolution_minutes": _avg(res_times),
        "reopen_rate": _pct(reopened, resolved),
        "first_response_measured": fr_done,
        "resolution_measured": res_done,
    }


def _desks_for(view, request, desk_param):
    qs = SupportDesk.objects.filter(workspace=view.workspace)
    if desk_param and desk_param != "all":
        qs = qs.filter(pk=desk_param)
    allowed = set(
        ProjectMember.objects.filter(member=request.user, is_active=True).values_list("project_id", flat=True)
    )
    return [d for d in qs if d.project_id in allowed]


class DashboardView(SupportTeamView):
    """GET /dashboard/?desk=<id|all>&days=30"""

    def get(self, request, slug):
        try:
            days = min(max(int(request.query_params.get("days", 30)), 1), 366)
        except ValueError:
            days = 30
        desks = _desks_for(self, request, request.query_params.get("desk", "all"))
        if not desks:
            return Response({"error": "No desk"}, status=status.HTTP_404_NOT_FOUND)
        now = timezone.now()
        since = now - timedelta(days=days)
        base = ticket_queryset(self.workspace).filter(desk__in=desks, merged_into__isnull=True)
        window = list(base.filter(issue__created_at__gte=since))
        open_now = list(base.exclude(issue__state__group__in=CLOSED_GROUPS))

        created_by_day = Counter(t.issue.created_at.date().isoformat() for t in window)
        resolved_by_day = Counter()
        for t in base.filter(sla__resolved_at__gte=since):
            resolved_by_day[t.sla.resolved_at.date().isoformat()] += 1
        volume = []
        for i in range(days + 1):
            d = (since + timedelta(days=i)).date().isoformat()
            volume.append({"date": d, "created": created_by_day.get(d, 0), "resolved": resolved_by_day.get(d, 0)})

        age_buckets = [("< 1 day", 1), ("1-3 days", 3), ("3-7 days", 7), ("> 7 days", None)]
        ages = Counter()
        for t in open_now:
            age = (now - t.issue.created_at).total_seconds() / 86400
            for label, limit in age_buckets:
                if limit is None or age < limit:
                    ages[label] += 1
                    break
        by_priority = Counter(t.issue.priority for t in open_now)
        by_state = Counter(t.issue.state.name if t.issue.state else "No state" for t in open_now)

        per_agent = defaultdict(list)
        for t in window:
            for user in t.issue.assignees.all():
                per_agent[user].append(t)
        open_per_agent = Counter()
        for t in open_now:
            for user in t.issue.assignees.all():
                open_per_agent[user] += 1
        agents = []
        for user in set(per_agent) | set(open_per_agent):
            tickets = per_agent.get(user, [])
            agents.append(
                {
                    "user": str(user.id),
                    "name": user.display_name or user.email,
                    "open": open_per_agent.get(user, 0),
                    "handled": len(tickets),
                    **sla_stats(tickets),
                }
            )
        agents.sort(key=lambda a: (-a["open"], a["name"]))

        per_desk = []
        if len(desks) > 1:
            for d in desks:
                tickets = [t for t in window if t.desk_id == d.id]
                per_desk.append(
                    {
                        "desk": str(d.id),
                        "name": d.display_name or d.project.name,
                        "created": len(tickets),
                        "open": sum(1 for t in open_now if t.desk_id == d.id),
                        **sla_stats(tickets),
                    }
                )
        return Response(
            {
                "days": days,
                "totals": {
                    "created": len(window),
                    "open": len(open_now),
                    "unassigned": sum(1 for t in open_now if not t.issue.assignees.all()),
                    "breached": base.exclude(issue__state__group__in=CLOSED_GROUPS).filter(sla_q_breached()).count(),
                    "breach_soon": base.exclude(issue__state__group__in=CLOSED_GROUPS).filter(sla_q_breach_soon()).count(),
                },
                "sla": sla_stats(window),
                "volume": volume,
                "backlog": {
                    "by_priority": [
                        {"priority": p, "label": P_LABEL[p], "count": by_priority.get(p, 0)} for p in PRIORITY_ORDER
                    ],
                    "by_state": [{"state": k, "count": v} for k, v in by_state.most_common()],
                    "by_age": [{"bucket": label, "count": ages.get(label, 0)} for label, _ in age_buckets],
                },
                "by_agent": agents,
                "by_desk": per_desk,
            }
        )


def _month_range(value):
    try:
        year, month = (int(x) for x in value.split("-"))
        start = datetime(year, month, 1, tzinfo=dt_timezone.utc)
    except (ValueError, AttributeError):
        return None
    end = datetime(year + (month == 12), month % 12 + 1, 1, tzinfo=dt_timezone.utc)
    return start, end


def _fmt_minutes(m):
    if m is None:
        return ""
    return f"{m // 60}h {m % 60:02d}m"


class MonthlySLAReportView(SupportTeamView):
    """GET /reports/sla-monthly/?customer=<id>&month=YYYY-MM[&export=csv]"""

    def get(self, request, slug):
        customer = Customer.objects.filter(workspace=self.workspace, pk=request.query_params.get("customer")).first()
        if customer is None:
            return Response({"customer": ["Pick a customer"]}, status=status.HTTP_400_BAD_REQUEST)
        month = request.query_params.get("month") or timezone.now().strftime("%Y-%m")
        rng = _month_range(month)
        if rng is None:
            return Response({"month": ["Use YYYY-MM"]}, status=status.HTTP_400_BAD_REQUEST)
        tickets = list(
            ticket_queryset(self.workspace)
            .filter(customer=customer, issue__created_at__gte=rng[0], issue__created_at__lt=rng[1], merged_into__isnull=True)
            .order_by("issue__created_at")
        )
        rows = []
        for t in tickets:
            sla = getattr(t, "sla", None)
            fr_ok = None if not sla or sla.first_response_target is None else sla.first_response_breached_at is None
            res_ok = None if not sla or sla.resolution_target is None else sla.resolution_breached_at is None
            rows.append(
                {
                    "key": f"{t.issue.project.identifier}-{t.issue.sequence_id}",
                    "name": t.issue.name,
                    "priority": P_LABEL.get(t.issue.priority, t.issue.priority),
                    "status": t.issue.state.name if t.issue.state else "",
                    "created_at": t.issue.created_at,
                    "first_response_minutes": sla.first_response_minutes_used if sla and t.first_response_at else None,
                    "first_response_target": sla.first_response_target if sla else None,
                    "first_response_met": fr_ok,
                    "resolved_at": sla.resolved_at if sla else None,
                    "resolution_minutes": sla.resolution_minutes_used if sla and sla.resolved_at else None,
                    "resolution_target": sla.resolution_target if sla else None,
                    "resolution_met": res_ok,
                    "reopened": bool(sla and sla.reopen_count),
                }
            )
        summary = {
            "tickets": len(tickets),
            "resolved": sum(1 for r in rows if r["resolved_at"]),
            "breached": sum(1 for r in rows if r["first_response_met"] is False or r["resolution_met"] is False),
            **sla_stats(tickets),
        }
        if request.query_params.get("export") == "csv":
            response = HttpResponse(content_type="text/csv")
            response["Content-Disposition"] = f'attachment; filename="sla-{customer.name}-{month}.csv"'.replace(" ", "_")
            w = csv.writer(response)
            w.writerow(["Key", "Title", "Priority", "Status", "Created", "First response", "FR target (min)", "FR met",
                        "Resolved", "Resolution", "Res target (min)", "Res met", "Reopened"])
            for r in rows:
                w.writerow([
                    r["key"], _csv_safe(r["name"]), r["priority"], r["status"], r["created_at"].isoformat(),
                    _fmt_minutes(r["first_response_minutes"]), r["first_response_target"] or "", _yn(r["first_response_met"]),
                    r["resolved_at"].isoformat() if r["resolved_at"] else "", _fmt_minutes(r["resolution_minutes"]),
                    r["resolution_target"] or "", _yn(r["resolution_met"]), "yes" if r["reopened"] else "no",
                ])
            return response
        return Response(
            {"customer": {"id": str(customer.id), "name": customer.name, "sla_tier": customer.sla_tier},
             "month": month, "summary": summary, "tickets": rows}
        )


def _csv_safe(text):
    """Stop spreadsheet formula injection from a ticket title."""
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _yn(value):
    return "" if value is None else ("yes" if value else "no")


# ---------------------------------------------------------------- shift handover


def _brief(t):
    sla = getattr(t, "sla", None)
    return {
        "id": str(t.id),
        "issue": str(t.issue_id),
        "key": f"{t.issue.project.identifier}-{t.issue.sequence_id}",
        "name": t.issue.name,
        "priority_label": P_LABEL.get(t.issue.priority, ""),
        "state_name": t.issue.state.name if t.issue.state else "",
        "customer_name": t.customer.name if t.customer else None,
        "assignees": [u.display_name or u.email for u in t.issue.assignees.all()],
        "escalation_level": t.escalation_level,
        "first_response_due_at": sla.first_response_due_at if sla else None,
        "resolution_due_at": sla.resolution_due_at if sla else None,
        "created_at": t.issue.created_at,
    }


class HandoverView(SupportTeamView):
    """GET /desks/<id>/handover/ — what the next shift must know. POST adds a note."""

    def _desk(self, request, pk):
        return next(iter(_desks_for(self, request, str(pk))), None)

    def get(self, request, slug, pk):
        desk = self._desk(request, pk)
        if desk is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        now = timezone.now()
        open_qs = ticket_queryset(self.workspace).filter(desk=desk, merged_into__isnull=True).exclude(
            issue__state__group__in=CLOSED_GROUPS
        )
        stale = open_qs.filter(issue__state_id=desk.waiting_state_id, last_customer_activity_at__lt=now - timedelta(days=2)) if desk.waiting_state_id else open_qs.none()
        notes = HandoverNote.objects.filter(desk=desk, created_at__gte=now - timedelta(hours=24)).select_related("author")
        return Response(
            {
                "generated_at": now,
                "p1_p2_open": [_brief(t) for t in open_qs.filter(issue__priority__in=("urgent", "high")).order_by("created_at")],
                "breached": [_brief(t) for t in open_qs.filter(sla_q_breached())],
                "about_to_breach": [_brief(t) for t in open_qs.filter(sla_q_breach_soon())],
                "unassigned": [_brief(t) for t in open_qs.filter(issue__assignees__isnull=True).distinct()[:50]],
                "waiting_over_two_days": [_brief(t) for t in stale],
                "notes": [
                    {"id": str(n.id), "body": n.body, "author": (n.author.display_name or n.author.email) if n.author else "",
                     "created_at": n.created_at}
                    for n in notes
                ],
            }
        )

    def post(self, request, slug, pk):
        desk = self._desk(request, pk)
        body = str(request.data.get("body", "")).strip()
        if desk is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        if not body:
            return Response({"body": ["Required"]}, status=status.HTTP_400_BAD_REQUEST)
        note = HandoverNote.objects.create(desk=desk, author=request.user, body=body[:5000])
        return Response({"id": str(note.id), "body": note.body, "created_at": note.created_at}, status=status.HTTP_201_CREATED)
