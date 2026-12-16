# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Time tracking API: estimates and work logs on work items, and a timesheet across projects."""

# Python imports
import csv
from datetime import datetime, time, timedelta
from uuid import UUID

# Django imports
from django.db.models import Q, Sum
from django.http import HttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

# Third party imports
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

# Module imports
from plane.app.views.base import TimezoneMixin
from plane.authentication.session import BaseSessionAuthentication
from plane.db.models import Issue, ProjectMember, User, Workspace, WorkspaceMember
from plane.roles import services as roles
from plane.roles.restrictions import hide_restricted
from plane.timetracking.duration import format_duration, parse_duration
from plane.timetracking.models import MAX_ENTRY_MINUTES, IssueEstimate, WorkLog
from plane.timetracking.services import adjust_remaining, issue_summary
from plane.workitems.activity import record_activity, worklog_value

ADMIN, MEMBER = 20, 15
MAX_ROWS = 5000


def _user_payload(user):
    return {
        "id": str(user.id),
        "display_name": user.display_name,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "avatar_url": user.avatar_url,
    }


def _log_payload(log):
    return {
        "id": str(log.id),
        "issue": str(log.issue_id),
        "project": str(log.project_id),
        "user": _user_payload(log.user),
        "started_at": log.started_at.isoformat(),
        "minutes": log.minutes,
        "duration": format_duration(log.minutes),
        "description": log.description,
        "billable": log.billable,
        # fork: approval state
        "status": log.status,
        "approved_by": str(log.approved_by_id) if log.approved_by_id else None,
        "approved_at": log.approved_at.isoformat() if log.approved_at else None,
        "rejection_note": log.rejection_note,
        "created_at": log.created_at.isoformat(),
        "updated_at": log.updated_at.isoformat(),
    }


def _remaining_text(summary):
    value = summary["remaining_minutes"]
    return format_duration(value) if value is not None else None


def _minutes(data, key, *, required=False, allow_zero=True):
    raw = data.get(key)
    if raw in (None, "") and not required:
        return None
    value = parse_duration(raw)
    if value is None or (value == 0 and not allow_zero):
        raise ValidationError({key: "Use a duration like 2h 30m, 45m, 1d or 1w (1d = 8h, 1w = 5d)."})
    return value


class BaseTimeView(TimezoneMixin, APIView):
    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def workspace_member(self, slug):
        workspace = Workspace.objects.filter(slug=slug).first()
        member = (
            WorkspaceMember.objects.filter(workspace=workspace, member=self.request.user, is_active=True).first()
            if workspace
            else None
        )
        if member is None:
            raise NotFound()
        return workspace, member

    def project_member(self, slug, project_id):
        """Members (not guests) of the project may read and log time. Anyone else gets a 404."""
        workspace, _ = self.workspace_member(slug)
        member = ProjectMember.objects.filter(
            workspace=workspace, project_id=project_id, member=self.request.user, is_active=True, role__gte=MEMBER
        ).first()
        if member is None:
            raise NotFound()
        return workspace, member

    def get_issue(self, slug, project_id, issue_id):
        workspace, member = self.project_member(slug, project_id)
        issue = Issue.issue_objects.filter(id=issue_id, project_id=project_id, workspace=workspace).first()
        if issue is None:
            raise NotFound()
        # Restricted field "time_tracking" on the person's custom role: hidden = not there, read-only = no writes
        mode = roles.field_mode(self.request.user, project_id, "time_tracking")
        if mode == "hidden":
            raise NotFound()
        if mode == "readonly" and self.request.method not in ("GET", "HEAD", "OPTIONS"):
            roles.require_field(self.request.user, project_id, "time_tracking")
        return issue, member


class IssueTimeView(BaseTimeView):
    """GET summary; PATCH estimates: {"original": "3d", "remaining": "1d 4h"} (empty clears)."""

    def get(self, request, slug, project_id, issue_id):
        issue, _ = self.get_issue(slug, project_id, issue_id)
        return Response(issue_summary(issue))

    def patch(self, request, slug, project_id, issue_id):
        issue, _ = self.get_issue(slug, project_id, issue_id)
        estimate = IssueEstimate.objects.filter(issue=issue).first() or IssueEstimate(
            issue=issue, project_id=issue.project_id
        )
        before = issue_summary(issue)
        if "original" in request.data:
            estimate.original_minutes = _minutes(request.data, "original")
            if "remaining" not in request.data:
                estimate.remaining_minutes = None  # recompute from the new original estimate
        if "remaining" in request.data:
            estimate.remaining_minutes = _minutes(request.data, "remaining")
        estimate.save()
        after = issue_summary(issue)
        for field, key in (("original_estimate", "original_minutes"), ("remaining_estimate", "remaining_minutes")):
            if before[key] != after[key]:
                record_activity(
                    issue,
                    request.user,
                    field,
                    format_duration(before[key]) if before[key] is not None else "",
                    format_duration(after[key]) if after[key] is not None else "",
                )
        return Response(after)


class IssueWorkLogListView(BaseTimeView):
    def get(self, request, slug, project_id, issue_id):
        issue, _ = self.get_issue(slug, project_id, issue_id)
        logs = WorkLog.objects.filter(issue=issue).select_related("user")
        return Response({"results": [_log_payload(log) for log in logs], "summary": issue_summary(issue)})

    def post(self, request, slug, project_id, issue_id):
        issue, _ = self.get_issue(slug, project_id, issue_id)
        worker = request.user
        for_user = request.data.get("user_id")
        if for_user and str(for_user) != str(request.user.id):
            roles.require(request.user, project_id, "log_work_for_others", "You can only log work for yourself.")
            worker = User.objects.filter(
                pk=for_user, member_project__project_id=project_id, member_project__is_active=True
            ).first()
            if worker is None:
                raise ValidationError({"user_id": "Not a member of this project."})
        minutes = _minutes(request.data, "time_spent", required=True, allow_zero=False)
        if minutes > MAX_ENTRY_MINUTES:
            raise ValidationError({"time_spent": "One entry can be at most 36h. Split longer work into several entries."})
        started_at = parse_datetime(str(request.data.get("started_at") or "")) or timezone.now()
        if timezone.is_naive(started_at):
            started_at = timezone.make_aware(started_at)
        if started_at > timezone.now() + timedelta(days=1):
            raise ValidationError({"started_at": "Work can't start in the future."})
        log = WorkLog.objects.create(
            issue=issue,
            project_id=issue.project_id,
            user=worker,
            started_at=started_at,
            minutes=minutes,
            description=str(request.data.get("description") or "")[:5000],
            billable=bool(request.data.get("billable", True)),
            created_by=request.user,
        )
        adjust_remaining(issue, minutes, _minutes(request.data, "remaining"))
        summary = issue_summary(issue)
        record_activity(
            issue,
            request.user,
            "worklog",
            "",
            worklog_value(
                format_duration(minutes), started_at, log.description, _remaining_text(summary)
            ),
            verb="created",
            comment=f"logged {format_duration(minutes)}",
            new_identifier=log.id,
        )
        return Response(
            {"log": _log_payload(log), "summary": summary}, status=status.HTTP_201_CREATED
        )


class IssueWorkLogDetailView(BaseTimeView):
    """Edit or delete an entry: your own, or anyone's if you are a project admin."""

    def entry(self, request, slug, project_id, issue_id, pk):
        issue, _ = self.get_issue(slug, project_id, issue_id)
        log = WorkLog.objects.filter(id=pk, issue=issue).select_related("user").first()
        if log is None:
            raise NotFound()
        if log.user_id != request.user.id and not roles.can(request.user, project_id, "log_work_for_others"):
            raise PermissionDenied("You can only change your own work log entries.")
        # fork: approved entries are locked; an approver reopens them first
        if log.status == WorkLog.Status.APPROVED and request.method in ("PATCH", "DELETE"):
            raise PermissionDenied("This entry is approved and locked. Ask an approver to reopen it.")
        return issue, log

    def patch(self, request, slug, project_id, issue_id, pk):
        issue, log = self.entry(request, slug, project_id, issue_id, pk)
        before = (log.minutes, log.started_at, log.description)
        if "time_spent" in request.data:
            minutes = _minutes(request.data, "time_spent", required=True, allow_zero=False)
            if minutes > MAX_ENTRY_MINUTES:
                raise ValidationError({"time_spent": "One entry can be at most 36h."})
            log.minutes = minutes
        if "started_at" in request.data:
            started_at = parse_datetime(str(request.data["started_at"]))
            if started_at is None:
                raise ValidationError({"started_at": "Invalid date."})
            log.started_at = started_at if not timezone.is_naive(started_at) else timezone.make_aware(started_at)
        if "description" in request.data:
            log.description = str(request.data["description"] or "")[:5000]
        if "billable" in request.data:
            log.billable = bool(request.data["billable"])
        log.updated_by = request.user
        if log.status == WorkLog.Status.REJECTED:
            # fork: editing a rejected entry sends it back for review
            log.status, log.rejection_note, log.approved_by, log.approved_at = WorkLog.Status.PENDING, "", None, None
        log.save()
        summary = issue_summary(issue)
        if before != (log.minutes, log.started_at, log.description):
            record_activity(
                issue,
                request.user,
                "worklog",
                worklog_value(format_duration(before[0]), before[1], before[2]),
                worklog_value(format_duration(log.minutes), log.started_at, log.description, _remaining_text(summary)),
                comment=f"edited a work log ({format_duration(log.minutes)})",
                new_identifier=log.id,
            )
        return Response({"log": _log_payload(log), "summary": summary})

    def delete(self, request, slug, project_id, issue_id, pk):
        issue, log = self.entry(request, slug, project_id, issue_id, pk)
        log.delete(soft=False)
        summary = issue_summary(issue)
        record_activity(
            issue,
            request.user,
            "worklog",
            worklog_value(format_duration(log.minutes), log.started_at, log.description),
            "",
            verb="deleted",
            comment="deleted a work log",
            old_identifier=log.id,
        )
        return Response({"summary": summary})


GROUPS = {
    "user": ("user_id", "user__display_name"),
    "project": ("project_id", "project__name"),
    "issue": ("issue_id", "issue__name"),
    "customer": ("issue__support_ticket__customer_id", "issue__support_ticket__customer__name"),
}


class TimesheetView(BaseTimeView):
    """
    Work logged across the projects you can see. Query: from, to (YYYY-MM-DD, default this month),
    project, user (repeatable), billable (true/false), status (repeatable: pending|approved|rejected), group_by (user|project|issue|customer|day),
    export=csv for a download.
    """

    def get(self, request, slug):
        workspace, ws_member = self.workspace_member(slug)
        if ws_member.role < MEMBER:
            raise NotFound()
        params = request.query_params
        today = timezone.localdate()
        start = parse_date(params.get("from") or "") or today.replace(day=1)
        end = parse_date(params.get("to") or "") or today
        if end < start:
            raise ValidationError({"to": "End date is before the start date."})
        tz = timezone.get_current_timezone()
        logs = WorkLog.objects.filter(
            workspace=workspace,
            started_at__gte=timezone.make_aware(datetime.combine(start, time.min), tz),
            started_at__lt=timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min), tz),
            issue__deleted_at__isnull=True,
        )
        # Workspace admins see every project; everyone else only projects they are a member of.
        if ws_member.role < ADMIN:
            visible = ProjectMember.objects.filter(
                workspace=workspace, member=request.user, is_active=True, role__gte=MEMBER
            ).values_list("project_id", flat=True)
            logs = logs.filter(project_id__in=visible)
        # Work logged on restricted items, and on projects where the person's role hides time tracking, stays out
        logs = hide_restricted(logs, ref="issue_id")
        shown = {str(p) for p in logs.order_by().values_list("project_id", flat=True).distinct()}
        hidden_projects = [p for p in shown if roles.field_mode(request.user, p, "time_tracking") == "hidden"]
        if hidden_projects:
            logs = logs.exclude(project_id__in=hidden_projects)
        if params.getlist("project"):
            logs = logs.filter(project_id__in=params.getlist("project"))
        if params.getlist("user"):
            logs = logs.filter(user_id__in=params.getlist("user"))
        if params.get("billable") in ("true", "false"):
            logs = logs.filter(billable=params["billable"] == "true")
        # fork: filter by approval status
        if params.get("status"):
            wanted = [v for v in params.getlist("status") if v in WorkLog.Status.values]
            if not wanted:
                raise ValidationError({"status": "Use pending, approved or rejected."})
            logs = logs.filter(status__in=wanted)

        totals = logs.aggregate(total_m=Sum("minutes"), billable_m=Sum("minutes", filter=Q(billable=True)))
        group_by = params.get("group_by", "user")
        if group_by == "day":
            from django.db.models.functions import TruncDate

            rows = (
                logs.annotate(key=TruncDate("started_at", tzinfo=tz))
                .values("key")
                .annotate(total_m=Sum("minutes"), billable_m=Sum("minutes", filter=Q(billable=True)))
                .order_by("key")
            )
            groups = [
                {"key": str(r["key"]), "label": str(r["key"]), "minutes": r["total_m"], "billable_minutes": r["billable_m"] or 0}
                for r in rows
            ]
        elif group_by in GROUPS:
            key, label = GROUPS[group_by]
            rows = (
                logs.values(key, label)
                .annotate(total_m=Sum("minutes"), billable_m=Sum("minutes", filter=Q(billable=True)))
                .order_by("-total_m")
            )
            groups = [
                {
                    "key": str(r[key]) if r[key] else None,
                    "label": r[label] or ("No customer" if group_by == "customer" else "—"),
                    "minutes": r["total_m"],
                    "billable_minutes": r["billable_m"] or 0,
                }
                for r in rows
            ]
        else:
            raise ValidationError({"group_by": "Use user, project, issue, customer or day."})

        entries = logs.select_related("user", "issue", "project", "issue__support_ticket__customer").order_by(
            "-started_at"
        )[:MAX_ROWS]

        if params.get("export") == "csv":
            response = HttpResponse(content_type="text/csv")
            response["Content-Disposition"] = f'attachment; filename="timesheet-{start}-{end}.csv"'
            writer = csv.writer(response)
            writer.writerow(["Date", "Person", "Project", "Work item", "Title", "Customer", "Hours", "Billable", "Description", "Status"])
            for log in entries:
                ticket = getattr(log.issue, "support_ticket", None)
                writer.writerow(
                    [
                        timezone.localtime(log.started_at, tz).date().isoformat(),
                        log.user.display_name,
                        log.project.name,
                        f"{log.project.identifier}-{log.issue.sequence_id}",
                        _csv_safe(log.issue.name),
                        _csv_safe(ticket.customer.name) if ticket and ticket.customer else "",
                        f"{log.minutes / 60:.2f}",
                        "yes" if log.billable else "no",
                        _csv_safe(log.description),
                        log.status,
                    ]
                )
            return response

        return Response(
            {
                "from": str(start),
                "to": str(end),
                "total_minutes": totals["total_m"] or 0,
                "billable_minutes": totals["billable_m"] or 0,
                "group_by": group_by,
                "groups": groups,
                "entries": [
                    {
                        **_log_payload(log),
                        "issue_key": f"{log.project.identifier}-{log.issue.sequence_id}",
                        "issue_name": log.issue.name,
                        "project_name": log.project.name,
                    }
                    for log in entries
                ],
                "truncated": logs.count() > MAX_ROWS,
                # fork: projects in the result where the viewer may approve other people's time
                "approver_projects": sorted(
                    {
                        str(p)
                        for p in {e.project_id for e in entries}
                        if roles.can(request.user, p, "approve_time")
                    }
                ),
            }
        )


class WorkLogReviewView(BaseTimeView):
    """
    fork: approve, reject or reopen work log entries.
    POST {"action": "approve"|"reject"|"reset", "note": "...", and either "ids": [...] or
    "user_id" + "from" + "to" (+ optional "project") for a person's week}. All or nothing: one entry
    you may not review (your own, or in a project where your role lacks approve_time) refuses the lot.
    """

    def post(self, request, slug):
        workspace, ws_member = self.workspace_member(slug)
        action = request.data.get("action")
        if action not in ("approve", "reject", "reset"):
            raise ValidationError({"action": "Use approve, reject or reset."})
        note = str(request.data.get("note") or "").strip()[:2000]
        if action == "reject" and not note:
            raise ValidationError({"note": "Say why the entry is rejected."})
        logs = WorkLog.objects.filter(workspace=workspace, issue__deleted_at__isnull=True)
        ids = request.data.get("ids")
        if ids:
            if not isinstance(ids, list) or len(ids) > 500:
                raise ValidationError({"ids": "Send up to 500 entry ids."})
            try:
                ids = [str(UUID(str(i))) for i in ids]
            except ValueError:
                raise ValidationError({"ids": "Invalid id."})
            logs = logs.filter(id__in=ids)
            expected = len(set(map(str, ids)))
        elif request.data.get("user_id") and request.data.get("from") and request.data.get("to"):
            start, end = parse_date(str(request.data["from"])), parse_date(str(request.data["to"]))
            if start is None or end is None or end < start:
                raise ValidationError({"from": "Give a valid date range."})
            tz = timezone.get_current_timezone()
            logs = logs.filter(
                user_id=request.data["user_id"],
                started_at__gte=timezone.make_aware(datetime.combine(start, time.min), tz),
                started_at__lt=timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min), tz),
            )
            if request.data.get("project"):
                logs = logs.filter(project_id=request.data["project"])
            # Bulk approve only touches what is waiting; it never overrides an earlier decision
            if action == "approve":
                logs = logs.filter(status=WorkLog.Status.PENDING)
            expected = None
        else:
            raise ValidationError({"ids": "Send entry ids, or user_id with from and to."})
        logs = list(logs.select_related("issue"))
        if not logs or (expected is not None and len(logs) != expected):
            raise NotFound()
        for log in logs:
            if log.user_id == request.user.id:
                raise PermissionDenied("You can't review your own work log entries.")
            if not ProjectMember.objects.filter(
                workspace=workspace, project_id=log.project_id, member=request.user, is_active=True, role__gte=MEMBER
            ).exists():
                raise NotFound()
            roles.require(request.user, log.project_id, "approve_time", "Your role can't approve time.")
        now = timezone.now()
        for log in logs:
            if action == "approve":
                log.status, log.rejection_note = WorkLog.Status.APPROVED, ""
                log.approved_by, log.approved_at = request.user, now
            elif action == "reject":
                log.status, log.rejection_note = WorkLog.Status.REJECTED, note
                log.approved_by, log.approved_at = request.user, now
            else:
                log.status, log.rejection_note = WorkLog.Status.PENDING, ""
                log.approved_by, log.approved_at = None, None
            log.updated_by = request.user
            log.save(update_fields=["status", "rejection_note", "approved_by", "approved_at", "updated_by", "updated_at"])
        return Response({"updated": len(logs), "status": logs[0].status if action != "reset" else "pending", "ids": [str(log.id) for log in logs]})


def _csv_safe(value):
    """Stop spreadsheet formula injection from text people typed."""
    text = str(value or "")
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text
