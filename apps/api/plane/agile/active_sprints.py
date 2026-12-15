# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Every running sprint across the boards you work on (Plane sells this as "Active cycles")."""

from django.db.models import Count, Q
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from plane.agile import services
from plane.agile.models import ACTIVE
from plane.authentication.session import BaseSessionAuthentication
from plane.db.models import Cycle, CycleIssue, ProjectMember, Workspace, WorkspaceMember

MEMBER = 15


class ActiveSprintsView(APIView):
    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request, slug):
        workspace = Workspace.objects.filter(slug=slug).first()
        if workspace is None or not WorkspaceMember.objects.filter(
            workspace=workspace, member=request.user, is_active=True, role__gte=MEMBER
        ).exists():
            raise NotFound()
        project_ids = ProjectMember.objects.filter(
            workspace=workspace, member=request.user, is_active=True, role__gte=MEMBER, project__archived_at__isnull=True
        ).values_list("project_id", flat=True)
        cycles = Cycle.objects.filter(project_id__in=project_ids, archived_at__isnull=True).select_related(
            "sprint_state", "project"
        )
        active = [c for c in cycles if services.status_of(c) == ACTIVE]
        counts = {
            row["cycle_id"]: row
            for row in CycleIssue.objects.filter(
                cycle__in=active, deleted_at__isnull=True, issue__deleted_at__isnull=True, issue__archived_at__isnull=True
            )
            .values("cycle_id")
            .annotate(
                total=Count("id"),
                done=Count("id", filter=Q(issue__state__group__in=["completed", "cancelled"])),
                started=Count("id", filter=Q(issue__state__group="started")),
            )
        }
        out = []
        for c in active:
            n = counts.get(c.id, {})
            out.append(
                {
                    "id": str(c.id),
                    "name": c.name,
                    "start_date": c.start_date,
                    "end_date": c.end_date,
                    "project": {"id": str(c.project_id), "name": c.project.name, "identifier": c.project.identifier},
                    "total": n.get("total", 0),
                    "done": n.get("done", 0),
                    "in_progress": n.get("started", 0),
                }
            )
        out.sort(key=lambda r: (r["project"]["name"].lower(), str(r["end_date"] or "")))
        return Response(out)
