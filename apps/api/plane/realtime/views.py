# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Auth check used by the live server before it streams a project's events to a browser."""

from django.db.models import Q
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from plane.authentication.session import BaseSessionAuthentication
from plane.db.models import ProjectMember, Workspace, WorkspaceMember

MEMBER = 15


class ProjectEventsAuthView(APIView):
    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request, slug, project_id):
        workspace = Workspace.objects.filter(slug=slug).first()
        if workspace is None or not WorkspaceMember.objects.filter(
            workspace=workspace, member=request.user, is_active=True
        ).exists():
            raise NotFound()
        # Customers (guests) follow their own board when it shows them every ticket; the event only
        # carries ids, the data itself is fetched through the permission-checked endpoints.
        allowed = ProjectMember.objects.filter(
            workspace=workspace, project_id=project_id, member=request.user, is_active=True
        ).filter(Q(role__gte=MEMBER) | Q(project__guest_view_all_features=True, project__archived_at__isnull=True)).exists()
        if not allowed:
            raise NotFound()
        return Response({"project_id": str(project_id), "user_id": str(request.user.id)})
