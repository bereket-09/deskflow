# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Recurring work items API: rules per project (admins and members), a preview and "Run now"."""

# Python imports
from datetime import date, time, timedelta
from types import SimpleNamespace

# Django imports
from django.utils import timezone

# Third party imports
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

# Module imports
from plane.authentication.session import BaseSessionAuthentication
from plane.db.models import EstimatePoint, IssueType, Label, ProjectMember, State
from plane.recurring import schedule, services
from plane.recurring.models import FREQUENCIES, RecurringRule

MEMBER = 15
MAX_RULES = 100
PRIORITIES = ("none", "urgent", "high", "medium", "low")


def rule_payload(r):
    return {
        "id": str(r.id),
        "name": r.name,
        "is_enabled": r.is_enabled,
        "title": r.title,
        "description_html": r.description_html,
        "type_id": str(r.type_id) if r.type_id else None,
        "priority": r.priority,
        "state_id": str(r.state_id) if r.state_id else None,
        "estimate_point_id": str(r.estimate_point_id) if r.estimate_point_id else None,
        "assignee_ids": [str(a) for a in r.assignee_ids or []],
        "label_ids": [str(label) for label in r.label_ids or []],
        "add_to_active_sprint": r.add_to_active_sprint,
        "frequency": r.frequency,
        "weekdays": r.weekdays or [],
        "month_day": r.month_day,
        "interval_days": r.interval_days,
        "run_time": r.run_time.strftime("%H:%M") if isinstance(r.run_time, time) else str(r.run_time)[:5],
        "start_date": r.start_date.isoformat() if isinstance(r.start_date, date) else r.start_date,
        "end_date": (r.end_date.isoformat() if isinstance(r.end_date, date) else r.end_date) if r.end_date else None,
        "timezone": r.timezone,
        "schedule_text": schedule.describe(r),
        "last_run_at": r.last_run_at.isoformat() if r.last_run_at else None,
        "next_run_at": r.next_run_at.isoformat() if r.next_run_at else None,
        "created_by": str(r.created_by_id) if r.created_by_id else None,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


class Base(APIView):
    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def project(self, slug, project_id):
        """Project admins and members. Guests, non-members and strangers get a 404."""
        member = (
            ProjectMember.objects.filter(
                project_id=project_id, project__workspace__slug=slug, member=self.request.user, is_active=True,
                project__archived_at__isnull=True,
            )
            .select_related("project", "project__workspace")
            .first()
        )
        if member is None or member.role < MEMBER:
            raise NotFound("Project not found.")
        return member.project

    def get_rule(self, project, pk):
        rule = RecurringRule.objects.filter(project=project, pk=pk).select_related("project", "created_by").first()
        if rule is None:
            raise NotFound("Rule not found.")
        return rule


def _ids(value, field):
    if value in (None, ""):
        return []
    if not isinstance(value, list) or len(value) > 50:
        raise ValidationError({field: "Send a list of ids."})
    return [str(v) for v in value]


def _fk_ok(model, pk, field, **extra):
    if pk in (None, ""):
        return None
    try:
        found = model.objects.filter(pk=pk, **extra).first()
    except Exception:
        found = None
    if found is None:
        raise ValidationError({field: "Not found in this project."})
    return found


def apply_payload(rule, data, project, partial):
    ws = project.workspace
    if not partial or "name" in data:
        name = str(data.get("name") or "").strip()
        if not name or len(name) > 255:
            raise ValidationError({"name": "A name of up to 255 characters is required."})
        rule.name = name
    if not partial or "title" in data:
        title = str(data.get("title") or "").strip()
        if not title or len(title) > 255:
            raise ValidationError({"title": "The work item needs a title of up to 255 characters."})
        rule.title = title
    if "description_html" in data:
        rule.description_html = str(data.get("description_html") or "<p></p>")[:100000]
    if "is_enabled" in data:
        rule.is_enabled = bool(data["is_enabled"])
    if "add_to_active_sprint" in data:
        rule.add_to_active_sprint = bool(data["add_to_active_sprint"])
    if "priority" in data:
        if data["priority"] not in PRIORITIES:
            raise ValidationError({"priority": f"Use one of: {', '.join(PRIORITIES)}."})
        rule.priority = data["priority"]
    if "type_id" in data:
        rule.type = _fk_ok(IssueType, data["type_id"], "type_id", workspace=ws)
    if "state_id" in data:
        rule.state = _fk_ok(State, data["state_id"], "state_id", project=project)
    if "estimate_point_id" in data:
        rule.estimate_point = _fk_ok(EstimatePoint, data["estimate_point_id"], "estimate_point_id", project=project)
    if "assignee_ids" in data:
        ids = _ids(data["assignee_ids"], "assignee_ids")
        valid = {
            str(m)
            for m in ProjectMember.objects.filter(project=project, member_id__in=ids, is_active=True, role__gte=MEMBER).values_list(
                "member_id", flat=True
            )
        }
        if set(ids) - valid:
            raise ValidationError({"assignee_ids": "Every assignee must be a member of this project."})
        rule.assignee_ids = ids
    if "label_ids" in data:
        ids = _ids(data["label_ids"], "label_ids")
        valid = {str(x) for x in Label.objects.filter(project=project, pk__in=ids).values_list("id", flat=True)}
        if set(ids) - valid:
            raise ValidationError({"label_ids": "Every label must belong to this project."})
        rule.label_ids = ids

    # Schedule
    if not partial or "frequency" in data:
        if data.get("frequency") not in FREQUENCIES:
            raise ValidationError({"frequency": f"Use one of: {', '.join(FREQUENCIES)}."})
        rule.frequency = data["frequency"]
    if "weekdays" in data:
        days = data["weekdays"]
        if not isinstance(days, list) or any(not isinstance(d, int) or isinstance(d, bool) or d < 0 or d > 6 for d in days):
            raise ValidationError({"weekdays": "Use numbers 0 (Monday) to 6 (Sunday)."})
        rule.weekdays = sorted(set(days))
    if rule.frequency == "weekly" and not rule.weekdays:
        raise ValidationError({"weekdays": "Pick at least one weekday."})
    if "month_day" in data:
        try:
            day = int(data["month_day"])
        except (TypeError, ValueError):
            day = 0
        if not 1 <= day <= 31:
            raise ValidationError({"month_day": "Use a day from 1 to 31."})
        rule.month_day = day
    if "interval_days" in data:
        try:
            n = int(data["interval_days"])
        except (TypeError, ValueError):
            n = 0
        if not 1 <= n <= 365:
            raise ValidationError({"interval_days": "Use a number of days from 1 to 365."})
        rule.interval_days = n
    if "run_time" in data or not partial:
        try:
            rule.run_time = time.fromisoformat(str(data.get("run_time") or "09:00")[:5])
        except ValueError:
            raise ValidationError({"run_time": "Use HH:MM."})
    if "timezone" in data or not partial:
        tz = str(data.get("timezone") or ws.timezone or "UTC")
        try:
            from zoneinfo import ZoneInfo

            ZoneInfo(tz)
        except Exception:
            raise ValidationError({"timezone": "Unknown timezone."})
        rule.timezone = tz
    if "start_date" in data or not partial:
        try:
            rule.start_date = date.fromisoformat(str(data.get("start_date") or timezone.now().date().isoformat())[:10])
        except ValueError:
            raise ValidationError({"start_date": "Use YYYY-MM-DD."})
    if "end_date" in data:
        raw = data["end_date"]
        try:
            rule.end_date = date.fromisoformat(str(raw)[:10]) if raw else None
        except ValueError:
            raise ValidationError({"end_date": "Use YYYY-MM-DD."})
    if rule.end_date and rule.end_date < rule.start_date:
        raise ValidationError({"end_date": "The end date is before the start date."})


def preview_dates(rule, count=5):
    return [
        {"at": moment.isoformat(), "date": day.isoformat()}
        for moment, day in schedule.occurrences_after(rule, timezone.now(), count)
    ]


class RuleListView(Base):
    def get(self, request, slug, project_id):
        project = self.project(slug, project_id)
        rules = RecurringRule.objects.filter(project=project)
        return Response([rule_payload(r) for r in rules])

    def post(self, request, slug, project_id):
        project = self.project(slug, project_id)
        if RecurringRule.objects.filter(project=project).count() >= MAX_RULES:
            raise ValidationError({"detail": f"At most {MAX_RULES} recurring rules per project."})
        rule = RecurringRule(project=project, workspace=project.workspace, created_by=request.user)
        apply_payload(rule, request.data, project, partial=False)
        rule.save()
        services.refresh_next_run(rule)
        return Response({**rule_payload(rule), "next_dates": preview_dates(rule)}, status=status.HTTP_201_CREATED)


class RuleDetailView(Base):
    def get(self, request, slug, project_id, pk):
        project = self.project(slug, project_id)
        rule = self.get_rule(project, pk)
        return Response({**rule_payload(rule), "next_dates": preview_dates(rule)})

    def patch(self, request, slug, project_id, pk):
        project = self.project(slug, project_id)
        rule = self.get_rule(project, pk)
        apply_payload(rule, request.data, project, partial=True)
        rule.updated_by = request.user
        rule.save()
        services.refresh_next_run(rule)
        return Response({**rule_payload(rule), "next_dates": preview_dates(rule)})

    def delete(self, request, slug, project_id, pk):
        project = self.project(slug, project_id)
        self.get_rule(project, pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class RuleRunView(Base):
    """Run now: create one item from the template immediately. The scheduled runs are not affected."""

    def post(self, request, slug, project_id, pk):
        project = self.project(slug, project_id)
        rule = self.get_rule(project, pk)
        issue = services.run_now(rule, request.user)
        if issue is None:
            raise ValidationError({"detail": "The work item could not be created. Check the template."})
        return Response(
            {"issue_id": str(issue.id), "key": f"{project.identifier}-{issue.sequence_id}", "rule": rule_payload(rule)},
            status=status.HTTP_201_CREATED,
        )


class PreviewView(Base):
    """The next five dates for a schedule that has not been saved yet."""

    def post(self, request, slug, project_id):
        project = self.project(slug, project_id)
        rule = RecurringRule(project=project, workspace=project.workspace)
        data = dict(request.data)
        data.setdefault("name", "preview")
        data.setdefault("title", "preview")
        apply_payload(rule, data, project, partial=False)
        return Response({"schedule_text": schedule.describe(rule), "next_dates": preview_dates(rule)})
