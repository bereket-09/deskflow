# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Small helpers for Jira-like board UI (quick filters)."""

# Django imports
from django.db.models import Count, Q

# Third party imports
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

# Module imports
from plane.db.models import IssueAssignee, ProjectMember
from plane.support.views.base import SupportTeamView


class AssigneeCountsView(SupportTeamView):
    """Open and total work items per assignee in one project, for the quick-filter avatar row."""

    def get(self, request, slug, project_id):
        if not ProjectMember.objects.filter(
            project_id=project_id, workspace=self.workspace, member=request.user, is_active=True
        ).exists():
            raise NotFound()
        rows = (
            IssueAssignee.objects.filter(
                project_id=project_id,
                workspace=self.workspace,
                issue__deleted_at__isnull=True,
                issue__archived_at__isnull=True,
                issue__is_draft=False,
            )
            .values("assignee_id")
            .annotate(
                total=Count("issue_id", distinct=True),
                open=Count(
                    "issue_id",
                    distinct=True,
                    filter=~Q(issue__state__group__in=["completed", "cancelled"]),
                ),
            )
        )
        return Response({str(r["assignee_id"]): {"open": r["open"], "total": r["total"]} for r in rows})
