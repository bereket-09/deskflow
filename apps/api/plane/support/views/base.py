# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from plane.app.views.base import TimezoneMixin
from plane.authentication.session import BaseSessionAuthentication
from plane.db.models import Workspace, WorkspaceMember

ADMIN, MEMBER = 20, 15


class SupportTeamView(TimezoneMixin, APIView):
    """Team-side support API. Only active workspace members (not guests, not clients) get in."""

    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]
    # Minimum workspace role for writes; reads need MEMBER.
    write_role = MEMBER

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        slug = kwargs.get("slug")
        workspace = Workspace.objects.filter(slug=slug).first()
        if workspace is None:
            raise NotFound()
        member = WorkspaceMember.objects.filter(
            workspace=workspace, member=request.user, is_active=True, role__gte=MEMBER
        ).first()
        if member is None:
            # Same answer as a missing workspace, so outsiders learn nothing.
            raise NotFound()
        if request.method not in ("GET", "HEAD", "OPTIONS") and member.role < self.write_role:
            raise PermissionDenied("You don't have the required permissions.")
        self.workspace = workspace
        self.member = member


def paginate(request, queryset, default=50, maximum=200):
    try:
        limit = min(max(int(request.query_params.get("limit", default)), 1), maximum)
        offset = max(int(request.query_params.get("offset", 0)), 0)
    except ValueError:
        limit, offset = default, 0
    total = queryset.count()
    return queryset[offset : offset + limit], {"total": total, "limit": limit, "offset": offset}
