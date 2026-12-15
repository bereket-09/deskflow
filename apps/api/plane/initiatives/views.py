# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Initiatives API (workspace-level) and project status updates."""

# Django imports
from django.db.models import Q

# Third party imports
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

# Module imports
from plane.authentication.session import BaseSessionAuthentication
from plane.db.models import Issue, Project, ProjectMember, Workspace, WorkspaceMember
from plane.initiatives.models import Initiative, InitiativeEpic, InitiativeProject, ProjectUpdate
from plane.initiatives.progress import epic_summaries, initiative_summary, project_summaries

ADMIN, MEMBER = 20, 15
STATUSES = {s for s, _ in Initiative.STATUS_CHOICES}
HEALTHS = {h for h, _ in ProjectUpdate.HEALTH_CHOICES}


def user_payload(user):
    if user is None:
        return None
    return {"id": str(user.id), "display_name": user.display_name, "avatar_url": user.avatar_url}


class WorkspaceAPIView(APIView):
    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def workspace_member(self, slug):
        """Non-members and guests get a 404, so the feature looks absent to them."""
        workspace = Workspace.objects.filter(slug=slug).first()
        if workspace is None:
            raise NotFound()
        member = WorkspaceMember.objects.filter(
            workspace=workspace, member=self.request.user, is_active=True, role__gte=MEMBER
        ).first()
        if member is None:
            raise NotFound()
        self.workspace, self.member = workspace, member
        return workspace

    def initiative(self, slug, initiative_id):
        workspace = self.workspace_member(slug)
        obj = Initiative.objects.filter(workspace=workspace, id=initiative_id).select_related("lead").first()
        if obj is None:
            raise NotFound()
        return obj


def parse_fields(workspace, data, partial):
    """Validate and normalise the writable initiative fields."""
    out = {}
    if "name" in data or not partial:
        name = (data.get("name") or "").strip()
        if not name:
            raise ValidationError({"name": "Name is required."})
        out["name"] = name[:255]
    if "description" in data:
        out["description"] = data.get("description") or ""
    if "status" in data:
        if data["status"] not in STATUSES:
            raise ValidationError({"status": "Unknown status."})
        out["status"] = data["status"]
    for key in ("start_date", "target_date"):
        if key in data:
            out[key] = data[key] or None
    if "lead" in data:
        lead = data["lead"]
        if lead:
            ok = WorkspaceMember.objects.filter(
                workspace=workspace, member_id=lead, is_active=True, role__gte=MEMBER
            ).exists()
            if not ok:
                raise ValidationError({"lead": "The lead must be a member of this workspace."})
        out["lead_id"] = lead or None
    start, target = out.get("start_date"), out.get("target_date")
    if isinstance(start, str) and isinstance(target, str) and start > target:
        raise ValidationError({"target_date": "The target date is before the start date."})
    return out


def base_payload(obj):
    return {
        "id": str(obj.id),
        "name": obj.name,
        "description": obj.description,
        "status": obj.status,
        "lead": str(obj.lead_id) if obj.lead_id else None,
        "lead_detail": user_payload(obj.lead),
        "start_date": obj.start_date.isoformat() if obj.start_date else None,
        "target_date": obj.target_date.isoformat() if obj.target_date else None,
        "created_at": obj.created_at.isoformat(),
    }


def links_of(obj):
    epic_ids = list(obj.epic_links.values_list("issue_id", flat=True))
    project_ids = list(obj.project_links.values_list("project_id", flat=True))
    return epic_ids, project_ids


class InitiativeListView(WorkspaceAPIView):
    def get(self, request, slug):
        workspace = self.workspace_member(slug)
        items = list(Initiative.objects.filter(workspace=workspace).select_related("lead"))
        out = []
        for obj in items:
            epic_ids, project_ids = links_of(obj)
            out.append(
                {
                    **base_payload(obj),
                    "epic_count": len(epic_ids),
                    "project_count": len(project_ids),
                    "progress": initiative_summary(epic_ids, project_ids),
                }
            )
        return Response(out)

    def post(self, request, slug):
        workspace = self.workspace_member(slug)
        fields = parse_fields(workspace, request.data, partial=False)
        obj = Initiative.objects.create(workspace=workspace, **fields)
        obj.refresh_from_db()
        return Response(self.detail(obj), status=status.HTTP_201_CREATED)

    @staticmethod
    def detail(obj):
        return InitiativeDetailView.payload(obj)


class InitiativeDetailView(WorkspaceAPIView):
    @staticmethod
    def payload(obj):
        epic_ids, project_ids = links_of(obj)
        epic_progress = epic_summaries(epic_ids)
        project_progress = project_summaries(project_ids)
        epics = Issue.issue_objects.filter(id__in=epic_ids).select_related("state", "project")
        projects = Project.objects.filter(id__in=project_ids)
        return {
            **base_payload(obj),
            "epic_count": len(epic_ids),
            "project_count": len(project_ids),
            "progress": initiative_summary(epic_ids, project_ids),
            "epics": [
                {
                    "id": str(e.id),
                    "key": f"{e.project.identifier}-{e.sequence_id}",
                    "name": e.name,
                    "project_id": str(e.project_id),
                    "project_name": e.project.name,
                    "state": {"name": e.state.name, "group": e.state.group, "color": e.state.color}
                    if e.state_id
                    else None,
                    "progress": epic_progress[e.id],
                }
                for e in epics
            ],
            "projects": [
                {
                    "id": str(p.id),
                    "name": p.name,
                    "identifier": p.identifier,
                    "logo_props": p.logo_props,
                    "progress": project_progress[p.id],
                }
                for p in projects
            ],
        }

    def get(self, request, slug, initiative_id):
        return Response(self.payload(self.initiative(slug, initiative_id)))

    def patch(self, request, slug, initiative_id):
        obj = self.initiative(slug, initiative_id)
        fields = parse_fields(self.workspace, request.data, partial=True)
        for key, value in fields.items():
            setattr(obj, key, value)
        obj.save()
        obj.refresh_from_db()
        return Response(self.payload(obj))

    def delete(self, request, slug, initiative_id):
        obj = self.initiative(slug, initiative_id)
        if self.member.role < ADMIN and obj.created_by_id != request.user.id:
            raise PermissionDenied("Only workspace admins or the creator can delete an initiative.")
        obj.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class InitiativeEpicView(WorkspaceAPIView):
    def post(self, request, slug, initiative_id):
        obj = self.initiative(slug, initiative_id)
        epic = Issue.issue_objects.filter(
            workspace=self.workspace, id=request.data.get("issue_id") or None, type__is_epic=True
        ).first()
        if epic is None:
            raise ValidationError({"issue_id": "Pick an epic of this workspace."})
        InitiativeEpic.objects.get_or_create(initiative=obj, issue=epic)
        return Response(InitiativeDetailView.payload(obj), status=status.HTTP_201_CREATED)

    def delete(self, request, slug, initiative_id, issue_id):
        obj = self.initiative(slug, initiative_id)
        InitiativeEpic.objects.filter(initiative=obj, issue_id=issue_id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class InitiativeProjectView(WorkspaceAPIView):
    def post(self, request, slug, initiative_id):
        obj = self.initiative(slug, initiative_id)
        project = Project.objects.filter(workspace=self.workspace, id=request.data.get("project_id") or None).first()
        if project is None:
            raise ValidationError({"project_id": "Pick a project of this workspace."})
        InitiativeProject.objects.get_or_create(initiative=obj, project=project)
        return Response(InitiativeDetailView.payload(obj), status=status.HTTP_201_CREATED)

    def delete(self, request, slug, initiative_id, project_id):
        obj = self.initiative(slug, initiative_id)
        InitiativeProject.objects.filter(initiative=obj, project_id=project_id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class EpicOptionsView(WorkspaceAPIView):
    """Epics of the workspace for the 'Add epic' picker."""

    def get(self, request, slug):
        workspace = self.workspace_member(slug)
        qs = Issue.issue_objects.filter(workspace=workspace, type__is_epic=True).select_related("project")
        q = (request.query_params.get("q") or "").strip()
        if q:
            qs = qs.filter(Q(name__icontains=q) | Q(project__identifier__iexact=q))
        return Response(
            [
                {"id": str(e.id), "key": f"{e.project.identifier}-{e.sequence_id}", "name": e.name,
                 "project_id": str(e.project_id)}
                for e in qs.order_by("project__identifier", "sequence_id")[:50]
            ]
        )


# ---------------------------------------------------------------- project updates


class ProjectUpdateBase(WorkspaceAPIView):
    def project_for(self, slug, project_id):
        """Project members (not guests) and workspace admins; everyone else gets a 404."""
        workspace = self.workspace_member(slug)
        project = Project.objects.filter(workspace=workspace, id=project_id).first()
        if project is None:
            raise NotFound()
        is_member = ProjectMember.objects.filter(
            project=project, member=self.request.user, is_active=True, role__gte=MEMBER
        ).exists()
        if not is_member and self.member.role < ADMIN:
            raise NotFound()
        return project


def update_payload(u):
    return {
        "id": str(u.id),
        "project": str(u.project_id),
        "health": u.health,
        "text": u.text,
        "author": user_payload(u.author),
        "created_at": u.created_at.isoformat(),
    }


class ProjectUpdateListView(ProjectUpdateBase):
    def get(self, request, slug, project_id):
        project = self.project_for(slug, project_id)
        qs = ProjectUpdate.objects.filter(project=project).select_related("author")[:100]
        return Response([update_payload(u) for u in qs])

    def post(self, request, slug, project_id):
        project = self.project_for(slug, project_id)
        health = request.data.get("health")
        if health not in HEALTHS:
            raise ValidationError({"health": "Pick On track, At risk or Off track."})
        text = (request.data.get("text") or "").strip()
        update = ProjectUpdate.objects.create(
            workspace=self.workspace, project=project, health=health, text=text, author=request.user
        )
        return Response(update_payload(update), status=status.HTTP_201_CREATED)


class ProjectUpdateDetailView(ProjectUpdateBase):
    def delete(self, request, slug, project_id, update_id):
        project = self.project_for(slug, project_id)
        update = ProjectUpdate.objects.filter(project=project, id=update_id).first()
        if update is None:
            raise NotFound()
        if update.author_id != request.user.id and self.member.role < ADMIN:
            raise PermissionDenied("Only the author or a workspace admin can delete an update.")
        update.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ProjectHealthView(WorkspaceAPIView):
    """Latest health per project, for the chips on the projects list and project header."""

    def get(self, request, slug):
        workspace = self.workspace_member(slug)
        qs = ProjectUpdate.objects.filter(workspace=workspace)
        if self.member.role < ADMIN:
            mine = ProjectMember.objects.filter(
                workspace=workspace, member=request.user, is_active=True, role__gte=MEMBER
            ).values_list("project_id", flat=True)
            qs = qs.filter(project_id__in=list(mine))
        out = {}
        # newest first, so the first row seen per project is its latest update
        for pid, health, created_at in qs.order_by("-created_at").values_list("project_id", "health", "created_at"):
            out.setdefault(str(pid), {"health": health, "created_at": created_at.isoformat()})
        return Response(out)
