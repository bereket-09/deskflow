# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Read-only agile reports API for project members."""

# Python imports
import uuid

# Third party imports
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

# Module imports
from plane.authentication.session import BaseSessionAuthentication
from plane.db.models import Cycle, Project, ProjectMember, Workspace, WorkspaceMember
from plane.reports import services

MEMBER = 15
VALID_METRICS = ("points", "count", "time")


def _uuid(value, field):
    if not value:
        raise ValidationError({field: f"Provide a {field} id."})
    try:
        return uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError):
        raise ValidationError({field: "Not a valid id."})


def _int_param(request, key, default, minimum, maximum):
    raw = request.query_params.get(key)
    if raw in (None, ""):
        return default
    try:
        value = int(raw)
    except (ValueError, TypeError):
        raise ValidationError({key: f"{key} must be an integer."})
    return max(minimum, min(maximum, value))


class BaseReportView(APIView):
    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def project_access(self, slug, project_id):
        """Project members (role >= 15, not guests) only. Anyone else gets a 404."""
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

    def get_cycle(self, project, sprint_id):
        cycle_id = _uuid(sprint_id, "sprint")
        cycle = Cycle.objects.filter(pk=cycle_id, project=project).select_related("sprint_state").first()
        if cycle is None:
            raise NotFound()
        return cycle


class SprintOptionsView(BaseReportView):
    def get(self, request, slug, project_id):
        project = self.project_access(slug, project_id)
        return Response({"sprints": services.list_sprints(project.id)})


class BurndownReportView(BaseReportView):
    def get(self, request, slug, project_id):
        project = self.project_access(slug, project_id)
        cycle = self.get_cycle(project, request.query_params.get("sprint"))
        metric = request.query_params.get("metric") or "points"
        if metric not in VALID_METRICS:
            raise ValidationError({"metric": f"Metric must be one of: {', '.join(VALID_METRICS)}."})
        return Response(services.get_burndown(project, cycle, metric=metric, skip_weekends=request.query_params.get("skip_weekends") in ("1", "true")))


class VelocityReportView(BaseReportView):
    def get(self, request, slug, project_id):
        project = self.project_access(slug, project_id)
        limit = _int_param(request, "limit", default=7, minimum=1, maximum=50)
        return Response(services.get_velocity(project, limit=limit))


class SprintReportView(BaseReportView):
    def get(self, request, slug, project_id):
        project = self.project_access(slug, project_id)
        cycle = self.get_cycle(project, request.query_params.get("sprint"))
        return Response(services.get_sprint_report(project, cycle))


class CreatedVsResolvedView(BaseReportView):
    def get(self, request, slug, project_id):
        project = self.project_access(slug, project_id)
        days = _int_param(request, "days", default=30, minimum=1, maximum=365)
        return Response(services.get_created_vs_resolved(project, days=days))


class CumulativeFlowView(BaseReportView):
    def get(self, request, slug, project_id):
        project = self.project_access(slug, project_id)
        days = _int_param(request, "days", default=30, minimum=1, maximum=365)
        return Response(services.get_cumulative_flow(project, days=days))


class ControlChartView(BaseReportView):
    def get(self, request, slug, project_id):
        project = self.project_access(slug, project_id)
        days = _int_param(request, "days", default=60, minimum=7, maximum=365)
        return Response(services.get_control_chart(project, days=days))


class TimeInStatusView(BaseReportView):
    """Time each work item spent in each status; optional ?sprint=, ?type=, ?issue=."""

    def get(self, request, slug, project_id):
        project = self.project_access(slug, project_id)
        sprint = self.get_cycle(project, request.query_params.get("sprint")) if request.query_params.get("sprint") else None
        issue_type = _uuid(request.query_params.get("type"), "type") if request.query_params.get("type") else None
        issue_id = _uuid(request.query_params.get("issue"), "issue") if request.query_params.get("issue") else None
        return Response(services.get_time_in_status(project, sprint=sprint, issue_type=issue_type, issue_id=issue_id))
