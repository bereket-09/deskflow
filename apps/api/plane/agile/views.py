# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Backlog and sprint API: Jira-style planning on top of Plane cycles."""

# Python imports
import uuid

# Django imports
from django.contrib.postgres.aggregates import ArrayAgg
from django.contrib.postgres.fields import ArrayField
from django.db.models import OuterRef, Subquery, Sum, UUIDField, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.dateparse import parse_datetime

# Third party imports
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

# Module imports
from plane.agile import services
from plane.agile.models import ACTIVE, CLOSED, PLANNED
from plane.authentication.session import BaseSessionAuthentication
from plane.roles import services as roles
from plane.db.models import Cycle, CycleIssue, IssueAssignee, Project, ProjectMember, Workspace, WorkspaceMember
from plane.timetracking.models import IssueEstimate

MEMBER = 15
MAX_ITEMS = 5000


def _iso(value):
    return value.isoformat() if value else None


def _uuid(value, field):
    try:
        return uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError):
        raise ValidationError({field: "Not a valid id."})


def _date(data, key):
    raw = data.get(key)
    if raw in (None, ""):
        return None
    value = parse_datetime(str(raw))
    if value is None:
        raise ValidationError({key: "Use an ISO date and time."})
    if value.tzinfo is None:
        value = timezone.make_aware(value, timezone.utc)
    return value


def _check_dates(start, end):
    if start and end and end < start:
        raise ValidationError({"end_date": "The end date can't be before the start date."})


def sprint_payload(cycle, stats=None, time_minutes=None, time_totals=None, people=None):
    state = services.cycle_state(cycle)
    row = (stats or {}).get(cycle.id, {})
    return {
        "id": str(cycle.id),
        "name": cycle.name,
        "status": services.status_of(cycle),
        "goal": state.goal if state else "",
        "start_date": _iso(cycle.start_date),
        "end_date": _iso(cycle.end_date),
        "sort_order": cycle.sort_order,
        "issue_count": row.get("issue_count", 0),
        "done_count": row.get("done_count", 0),
        "estimate_total": row.get("estimate_total", 0),
        "time_estimate_minutes": (time_minutes or {}).get(cycle.id, 0),
        "time_by_category": (time_totals or {}).get(cycle.id, {"todo": 0, "in_progress": 0, "done": 0}),
        "assignee_ids": (people or {}).get(cycle.id, []),
        "started_at": _iso(state.started_at) if state else None,
        "completed_at": _iso(state.completed_at) if state else None,
        "carried_over_to": str(state.carried_over_to_id) if state and state.carried_over_to_id else None,
        "carried_over_count": state.carried_over_count if state else 0,
    }


class BaseAgileView(APIView):
    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def project_access(self, slug, project_id):
        """Project members (not guests) only. Anyone else gets a 404."""
        workspace = Workspace.objects.filter(slug=slug).first()
        if workspace is None or not WorkspaceMember.objects.filter(
            workspace=workspace, member=self.request.user, is_active=True
        ).exists():
            raise NotFound()
        member = ProjectMember.objects.filter(
            workspace=workspace, project_id=project_id, member=self.request.user, is_active=True, role__gte=MEMBER
        ).first()
        project = Project.objects.filter(pk=project_id, workspace=workspace).first() if member else None
        if project is None:
            raise NotFound()
        return project

    def get_cycle(self, project, pk):
        cycle = Cycle.objects.filter(pk=pk, project=project).select_related("sprint_state").first()
        if cycle is None:
            raise NotFound()
        return cycle


class BacklogView(BaseAgileView):
    def get(self, request, slug, project_id):
        project = self.project_access(slug, project_id)
        rows = services.open_cycles(project.id)
        ids = [c.id for c, _ in rows]
        stats = services.sprint_stats(project.id, ids)
        time_minutes = {
            r["issue__issue_cycle__cycle_id"]: r["total"] or 0
            for r in IssueEstimate.objects.filter(
                issue__issue_cycle__cycle_id__in=ids,
                issue__issue_cycle__deleted_at__isnull=True,
                issue__in=services.valid_issues(project.id),
            )
            .values("issue__issue_cycle__cycle_id")
            .annotate(total=Sum("original_minutes"))
            .values("issue__issue_cycle__cycle_id", "total")
        }
        time_totals, people = services.sprint_time_totals(project.id, ids)
        return Response(
            {
                "sprints": [sprint_payload(c, stats, time_minutes, time_totals, people) for c, _ in rows],
                "backlog_count": services.backlog_items(project.id, ids).count(),
                "completed_count": services.completed_sprints(project.id).count(),
            }
        )


def item_rows_payload(project, qs):
    """Row dicts shared by the backlog and the custom sections."""
    assignees = (
        IssueAssignee.objects.filter(issue_id=OuterRef("pk"))
        .values("issue_id")
        .annotate(ids=ArrayAgg("assignee_id"))
        .values("ids")
    )
    total = qs.count()
    rows = (
        qs.select_related("state")
        .annotate(
            assignee_ids=Coalesce(Subquery(assignees), Value([], output_field=ArrayField(UUIDField()))),
        )
        .order_by("sort_order", "sequence_id")
        .values(
            "id",
            "sequence_id",
            "name",
            "priority",
            "sort_order",
            "type_id",
            "parent_id",
            "estimate_point__value",
            "state_id",
            "state__name",
            "state__group",
            "state__color",
            "assignee_ids",
        )[:MAX_ITEMS]
    )
    rows = list(rows)
    issue_ids = [r["id"] for r in rows]
    epics = services.epics_for(project, issue_ids)
    times = services.time_for(issue_ids)
    items = [
        {
            "id": str(r["id"]),
            "sequence_id": r["sequence_id"],
            "project_identifier": project.identifier,
            "name": r["name"],
            "state": {
                "id": str(r["state_id"]) if r["state_id"] else None,
                "name": r["state__name"],
                "group": r["state__group"],
                "color": r["state__color"],
            },
            "priority": r["priority"],
            "assignee_ids": [str(a) for a in r["assignee_ids"]],
            "type_id": str(r["type_id"]) if r["type_id"] else None,
            "estimate_point": r["estimate_point__value"],
            "sort_order": r["sort_order"],
            "parent_id": str(r["parent_id"]) if r["parent_id"] else None,
            "epic": epics.get(r["id"]),
            "time": times[r["id"]],
        }
        for r in rows
    ]
    return {"items": items, "count": total}


class BacklogItemsView(BaseAgileView):
    def get(self, request, slug, project_id):
        project = self.project_access(slug, project_id)
        target = request.query_params.get("sprint") or services.BACKLOG
        if target != services.BACKLOG:
            target = _uuid(target, "sprint")
            if not Cycle.objects.filter(pk=target, project=project).exists():
                raise NotFound()
        return Response(item_rows_payload(project, services.section_items(project.id, target)))


class BacklogMoveView(BaseAgileView):
    def post(self, request, slug, project_id):
        project = self.project_access(slug, project_id)
        raw_ids = request.data.get("issue_ids")
        if not isinstance(raw_ids, list) or not raw_ids or len(raw_ids) > 500:
            raise ValidationError({"issue_ids": "Send between 1 and 500 work item ids."})
        ids = list(dict.fromkeys(_uuid(i, "issue_ids") for i in raw_ids))
        to = request.data.get("to")
        if to != services.BACKLOG:
            to = _uuid(to, "to")
            if not any(c.id == to for c, _ in services.open_cycles(project.id)):
                raise ValidationError({"to": "Pick a planned or active sprint, or 'backlog'."})
        before = _uuid(request.data["before_id"], "before_id") if request.data.get("before_id") else None
        after = _uuid(request.data["after_id"], "after_id") if request.data.get("after_id") else None
        roles.require_edit_items(request.user, project.id, ids)
        moved = services.move_items(project, ids, to, before, after, actor=request.user)
        return Response({"moved": [str(i) for i in moved]})


class SprintListView(BaseAgileView):
    def post(self, request, slug, project_id):
        project = self.project_access(slug, project_id)
        roles.require(request.user, project.id, "manage_sprints")
        start, end = _date(request.data, "start_date"), _date(request.data, "end_date")
        _check_dates(start, end)
        name = str(request.data.get("name") or "")[:255]
        cycle = services.create_sprint(project, request.user, name, start, end, str(request.data.get("goal") or ""))
        cycle = self.get_cycle(project, cycle.pk)
        return Response(sprint_payload(cycle), status=status.HTTP_201_CREATED)


class SprintDetailView(BaseAgileView):
    def patch(self, request, slug, project_id, pk):
        project = self.project_access(slug, project_id)
        roles.require(request.user, project.id, "manage_sprints")
        cycle = self.get_cycle(project, pk)
        data = request.data
        if "name" in data:
            name = str(data.get("name") or "").strip()
            if not name:
                raise ValidationError({"name": "A sprint needs a name."})
            cycle.name = name[:255]
        if "start_date" in data:
            cycle.start_date = _date(data, "start_date")
        if "end_date" in data:
            cycle.end_date = _date(data, "end_date")
        _check_dates(cycle.start_date, cycle.end_date)
        cycle.save()
        if "goal" in data:
            state = services.ensure_state(cycle)
            state.goal = str(data.get("goal") or "")
            state.save()
        return Response(sprint_payload(self.get_cycle(project, pk), services.sprint_stats(project.id, [cycle.id])))

    def delete(self, request, slug, project_id, pk):
        project = self.project_access(slug, project_id)
        roles.require(request.user, project.id, "manage_sprints")
        cycle = self.get_cycle(project, pk)
        if services.status_of(cycle) == CLOSED:
            raise ValidationError({"detail": "Completed sprints can't be deleted."})
        for issue_id in CycleIssue.objects.filter(cycle=cycle).values_list("issue_id", flat=True):
            services.record_sprint_change(issue_id, request.user, cycle, None)
        CycleIssue.objects.filter(cycle=cycle).delete()
        cycle.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class SprintStartView(BaseAgileView):
    def post(self, request, slug, project_id, pk):
        project = self.project_access(slug, project_id)
        roles.require(request.user, project.id, "manage_sprints")
        cycle = self.get_cycle(project, pk)
        if services.status_of(cycle) != PLANNED:
            raise ValidationError({"detail": "Only a planned sprint can be started."})
        data = request.data
        start = _date(data, "start_date") or timezone.now()
        end = _date(data, "end_date") or cycle.end_date
        if end is None:
            raise ValidationError({"end_date": "Set an end date to start the sprint."})
        _check_dates(start, end)
        name = str(data.get("name") or "").strip()
        if name:
            cycle.name = name[:255]
        cycle.start_date, cycle.end_date = start, end
        cycle.save()
        state = services.ensure_state(cycle)
        state.status = ACTIVE
        state.started_at = timezone.now()
        if "goal" in data:
            state.goal = str(data.get("goal") or "")
        state.save()
        return Response(sprint_payload(self.get_cycle(project, pk), services.sprint_stats(project.id, [cycle.id])))


class SprintCompleteView(BaseAgileView):
    def post(self, request, slug, project_id, pk):
        project = self.project_access(slug, project_id)
        roles.require(request.user, project.id, "manage_sprints")
        cycle = self.get_cycle(project, pk)
        if services.status_of(cycle) != ACTIVE:
            raise ValidationError({"detail": "Only an active sprint can be completed."})
        try:
            target, moved = services.complete_sprint(cycle, request.user, request.data.get("move_open_to") or services.BACKLOG)
        except ValueError as exc:
            raise ValidationError({"move_open_to": str(exc)})
        done = services.sprint_stats(project.id, [cycle.id])[cycle.id]
        return Response(
            {
                "sprint": sprint_payload(self.get_cycle(project, pk), {cycle.id: done}),
                "moved_count": moved,
                "target": sprint_payload(self.get_cycle(project, target.pk)) if target else None,
            }
        )


class CompletedSprintsView(BaseAgileView):
    def get(self, request, slug, project_id):
        project = self.project_access(slug, project_id)
        try:
            page = max(int(request.query_params.get("page", 1)), 1)
            size = min(max(int(request.query_params.get("page_size", 20)), 1), 100)
        except ValueError:
            raise ValidationError({"page": "Page and page_size must be numbers."})
        qs = services.completed_sprints(project.id)
        total = qs.count()
        cycles = list(qs[(page - 1) * size : page * size])
        stats = services.sprint_stats(project.id, [c.id for c in cycles])
        return Response(
            {
                "results": [sprint_payload(c, stats) for c in cycles],
                "count": total,
                "page": page,
                "page_size": size,
                "has_next": page * size < total,
            }
        )
