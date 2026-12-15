# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from plane.authentication.session import BaseSessionAuthentication
from plane.access import invites
from plane.bgtasks.workspace_invitation_task import workspace_invitation
from plane.db.models import Project, ProjectMember, ProjectMemberInvite, Workspace, WorkspaceMember
from plane.utils.host import base_host


class BoardInvitesView(APIView):
    """POST: invite people to boards by email. GET: pending invites (optionally one board)."""

    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request, slug):
        try:
            workspace, projects, emails, kind = invites.parse_request(request, slug)
        except invites.InviteError as e:
            return Response({"error": str(e)}, status=e.status)
        results = invites.invite(request, workspace, projects, emails, kind)
        site = base_host(request=request, is_app=True)
        for r in results:
            if r["status"] == "invited" and r.pop("fresh"):
                workspace_invitation.delay(r["email"], workspace.id, r["token"], site, request.user.email)
            r.pop("fresh", None)
            token = r.pop("token", None)
            if token:
                r["invite_link"] = f"/workspace-invitations/?invitation_id={r['invite_id']}&slug={slug}&token={token}"
        return Response({"results": results}, status=status.HTTP_201_CREATED)

    def _visible_projects(self, request, workspace):
        wm = WorkspaceMember.objects.filter(workspace=workspace, member=request.user, is_active=True).first()
        if wm is None:
            return None
        projects = Project.objects.filter(workspace=workspace, archived_at__isnull=True)
        if wm.role >= invites.ADMIN:
            return projects
        return projects.filter(
            project_projectmember__member=request.user,
            project_projectmember__is_active=True,
            project_projectmember__role=invites.ADMIN,
        )

    def get(self, request, slug):
        workspace = Workspace.objects.filter(slug=slug).first()
        projects = self._visible_projects(request, workspace) if workspace else None
        if projects is None:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)
        project_id = request.GET.get("project_id")
        if project_id:
            projects = projects.filter(id=project_id)
        return Response({"results": invites.pending(workspace, list(projects.values_list("id", flat=True)))})

    def delete(self, request, slug):
        """Withdraw a pending invite for one board (project_id) or all the boards the caller manages."""
        workspace = Workspace.objects.filter(slug=slug).first()
        projects = self._visible_projects(request, workspace) if workspace else None
        email = str(request.GET.get("email", "")).strip().lower()
        if projects is None or not email:
            return Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)
        if request.GET.get("project_id"):
            projects = projects.filter(id=request.GET["project_id"])
        ProjectMemberInvite.objects.filter(
            workspace=workspace, email__iexact=email, accepted=False, project__in=projects
        ).delete()
        # No board left: drop the workspace invite too, so the person is not invited to nothing.
        if not ProjectMemberInvite.objects.filter(workspace=workspace, email__iexact=email, accepted=False).exists():
            from plane.db.models import WorkspaceMemberInvite

            WorkspaceMemberInvite.objects.filter(workspace=workspace, email__iexact=email, accepted=False).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
