# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Templates API: work item templates per project, project templates per workspace."""

from django.db.models import Q
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from plane.authentication.session import BaseSessionAuthentication
from plane.db.models import Issue, Project, ProjectMember, Workspace, WorkspaceMember
from plane.templates import services
from plane.templates.models import ProjectTemplate, WorkItemTemplate

MEMBER, ADMIN = 15, 20


def _name(data, required=True):
    name = str(data.get("name") or "").strip()
    if required and not name:
        raise ValidationError({"name": "A name is required."})
    if len(name) > 255:
        raise ValidationError({"name": "At most 255 characters."})
    return name


def _wi_payload(t):
    return {
        "id": str(t.id),
        "name": t.name,
        "description": t.description,
        "project": str(t.project_id) if t.project_id else None,
        "data": t.data,
        "updated_at": t.updated_at.isoformat(),
    }


def _pt_payload(t, full=False):
    d = t.data or {}
    payload = {
        "id": str(t.id),
        "name": t.name,
        "description": t.description,
        "updated_at": t.updated_at.isoformat(),
        "summary": {
            "states": len(d.get("states") or []),
            "labels": len(d.get("labels") or []),
            "work_types": len(d.get("work_types") or []),
            "custom_fields": len(d.get("custom_fields") or []),
            "views": len(d.get("views") or []),
            "workflow_transitions": len((d.get("workflow") or {}).get("transitions") or []),
            "board_columns": len((d.get("board") or {}).get("columns") or []),
            "work_item_templates": len(d.get("work_item_templates") or []),
        },
    }
    if full:
        payload["data"] = d
    return payload


class ProjectScoped(APIView):
    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def member(self, slug, project_id, min_role=MEMBER):
        member = (
            ProjectMember.objects.filter(
                project_id=project_id,
                project__workspace__slug=slug,
                member=self.request.user,
                is_active=True,
                project__archived_at__isnull=True,
            )
            .select_related("project", "project__workspace")
            .first()
        )
        if member is None or member.role < MEMBER:
            raise NotFound("Project not found.")
        if member.role < min_role:
            raise PermissionDenied("Only project admins can change this.")
        return member

    def get_template(self, project, pk):
        t = WorkItemTemplate.objects.filter(Q(project=project) | Q(project__isnull=True, workspace=project.workspace), pk=pk).first()
        if t is None:
            raise NotFound("Template not found.")
        return t


class WorkItemTemplateListView(ProjectScoped):
    def get(self, request, slug, project_id):
        project = self.member(slug, project_id).project
        qs = WorkItemTemplate.objects.filter(Q(project=project) | Q(project__isnull=True, workspace=project.workspace))
        return Response([_wi_payload(t) for t in qs])

    def post(self, request, slug, project_id):
        project = self.member(slug, project_id, ADMIN).project
        data = services.clean_template_data(request.data.get("data") or {}, project)
        t = WorkItemTemplate.objects.create(
            project=project,
            workspace=project.workspace,
            name=_name(request.data),
            description=str(request.data.get("description") or "")[:500],
            data=data,
            created_by=request.user,
        )
        return Response(_wi_payload(t), status=status.HTTP_201_CREATED)


class WorkItemTemplateDetailView(ProjectScoped):
    def get(self, request, slug, project_id, pk):
        project = self.member(slug, project_id).project
        return Response(_wi_payload(self.get_template(project, pk)))

    def patch(self, request, slug, project_id, pk):
        project = self.member(slug, project_id, ADMIN).project
        t = self.get_template(project, pk)
        if t.project_id is None:
            raise PermissionDenied("Workspace templates are managed by workspace admins.")
        if "name" in request.data:
            t.name = _name(request.data)
        if "description" in request.data:
            t.description = str(request.data.get("description") or "")[:500]
        if "data" in request.data:
            t.data = services.clean_template_data(request.data["data"], project)
        t.updated_by = request.user
        t.save()
        return Response(_wi_payload(t))

    def delete(self, request, slug, project_id, pk):
        project = self.member(slug, project_id, ADMIN).project
        t = self.get_template(project, pk)
        if t.project_id is None:
            raise PermissionDenied("Workspace templates are managed by workspace admins.")
        t.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class WorkItemTemplateCreateView(ProjectScoped):
    """Create a whole work item from a template in one call."""

    def post(self, request, slug, project_id, pk):
        project = self.member(slug, project_id).project
        t = self.get_template(project, pk)
        issue = services.create_issue_from_template(t, project, request.user, request.data)
        return Response({"id": str(issue.id), "sequence_id": issue.sequence_id}, status=status.HTTP_201_CREATED)


class ApplyWorkItemTemplateView(ProjectScoped):
    """Add a template's labels, assignees, fields, checklists and sub-items to an item that already exists."""

    def post(self, request, slug, project_id, issue_id):
        project = self.member(slug, project_id).project
        t = self.get_template(project, request.data.get("template_id"))
        issue = Issue.issue_objects.filter(pk=issue_id, project=project).first()
        if issue is None:
            raise NotFound("Work item not found.")
        services.apply_to_issue(t, issue, request.user, core=bool(request.data.get("core", True)))
        return Response({"id": str(issue.id)})


class SaveProjectAsTemplateView(ProjectScoped):
    def post(self, request, slug, project_id):
        project = self.member(slug, project_id, ADMIN).project
        t = ProjectTemplate.objects.create(
            workspace=project.workspace,
            name=_name(request.data),
            description=str(request.data.get("description") or "")[:500],
            data=services.snapshot_project(project),
            created_by=request.user,
        )
        return Response(_pt_payload(t), status=status.HTTP_201_CREATED)


class WorkspaceScoped(APIView):
    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def workspace(self, slug, min_role=MEMBER):
        ws = Workspace.objects.filter(slug=slug).first()
        member = (
            WorkspaceMember.objects.filter(workspace=ws, member=self.request.user, is_active=True).first() if ws else None
        )
        if member is None or member.role < MEMBER:
            raise NotFound("Workspace not found.")
        if member.role < min_role:
            raise PermissionDenied("Only workspace admins can change this.")
        return ws

    def get_template(self, ws, pk):
        t = ProjectTemplate.objects.filter(workspace=ws, pk=pk).first()
        if t is None:
            raise NotFound("Template not found.")
        return t


class ProjectTemplateListView(WorkspaceScoped):
    def get(self, request, slug):
        ws = self.workspace(slug)
        return Response([_pt_payload(t) for t in ProjectTemplate.objects.filter(workspace=ws)])


class ProjectTemplateDetailView(WorkspaceScoped):
    def get(self, request, slug, pk):
        ws = self.workspace(slug)
        return Response(_pt_payload(self.get_template(ws, pk), full=True))

    def patch(self, request, slug, pk):
        ws = self.workspace(slug, ADMIN)
        t = self.get_template(ws, pk)
        if "name" in request.data:
            t.name = _name(request.data)
        if "description" in request.data:
            t.description = str(request.data.get("description") or "")[:500]
        t.save()
        return Response(_pt_payload(t))

    def delete(self, request, slug, pk):
        ws = self.workspace(slug, ADMIN)
        self.get_template(ws, pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class CreateProjectFromTemplateView(WorkspaceScoped):
    def post(self, request, slug, pk):
        ws = self.workspace(slug)
        t = self.get_template(ws, pk)
        project = services.create_project_from_template(
            t, ws, request.user, request.data.get("name"), request.data.get("identifier"), request.data.get("description") or ""
        )
        return Response({"id": str(project.id), "identifier": project.identifier}, status=status.HTTP_201_CREATED)
