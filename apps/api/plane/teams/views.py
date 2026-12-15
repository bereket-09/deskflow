# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Teams API. Admins group projects; everyone sees the teams through the projects they belong to."""

from django.db import transaction
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from plane.authentication.session import BaseSessionAuthentication
from plane.db.models import Project, ProjectMember, Workspace, WorkspaceMember
from plane.teams.models import ProjectTeam, ProjectTeamLink

ADMIN = 20
MAX_NAME = 100


class BaseTeamView(APIView):
    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def workspace_member(self, slug):
        workspace = Workspace.objects.filter(slug=slug).first()
        member = (
            WorkspaceMember.objects.filter(workspace=workspace, member=self.request.user, is_active=True).first()
            if workspace
            else None
        )
        if member is None:
            raise NotFound("Workspace not found")
        return workspace, member

    def require_admin(self, member):
        if member.role < ADMIN:
            raise PermissionDenied("Only workspace admins can manage teams")

    def visible_projects(self, workspace, member):
        """Projects the caller may see: admins all, everyone else the boards they belong to."""
        qs = Project.objects.filter(workspace=workspace, archived_at__isnull=True)
        if member.role < ADMIN:
            mine = ProjectMember.objects.filter(member=self.request.user, is_active=True).values("project_id")
            qs = qs.filter(id__in=mine)
        return qs.order_by("name")


def _project_payload(project):
    return {"id": str(project.id), "identifier": project.identifier, "name": project.name}


def _team_payload(team, projects):
    ids = ", ".join(f'"{p.identifier}"' for p in projects)
    return {
        "id": str(team.id),
        "name": team.name,
        "description": team.description,
        "sort_order": team.sort_order,
        "projects": [_project_payload(p) for p in projects],
        # ready to run through the JQL search (the team page and the issue navigator)
        "jql": f"project in ({ids}) ORDER BY updated DESC" if projects else "",
    }


def _links(team, visible_by_id):
    rows = ProjectTeamLink.objects.filter(team=team).order_by("sort_order", "created_at")
    return [visible_by_id[r.project_id] for r in rows if r.project_id in visible_by_id]


def _clean_name(data, current=None):
    name = str(data.get("name", current or "")).strip()
    if not name or len(name) > MAX_NAME:
        raise ValidationError({"name": "A team needs a name of up to 100 characters."})
    return name


def _set_projects(workspace, team, project_ids):
    """Make `project_ids` the team's projects. A project already in another team moves here."""
    if not isinstance(project_ids, list):
        raise ValidationError({"project_ids": "Expected a list of project ids."})
    projects = list(Project.objects.filter(workspace=workspace, id__in=project_ids))
    if len(projects) != len(set(map(str, project_ids))):
        raise ValidationError({"project_ids": "Unknown project."})
    by_id = {str(p.id): p for p in projects}
    ProjectTeamLink.objects.filter(team=team).exclude(project_id__in=[p.id for p in projects]).delete()
    ProjectTeamLink.objects.filter(project_id__in=[p.id for p in projects]).exclude(team=team).delete()
    existing = set(ProjectTeamLink.objects.filter(team=team).values_list("project_id", flat=True))
    for position, pid in enumerate(project_ids):
        project = by_id[str(pid)]
        if project.id in existing:
            ProjectTeamLink.objects.filter(team=team, project=project).update(sort_order=65535 + position)
        else:
            ProjectTeamLink.objects.create(team=team, project=project, workspace=workspace, sort_order=65535 + position)


class TeamListView(BaseTeamView):
    def get(self, request, slug):
        workspace, member = self.workspace_member(slug)
        visible = {p.id: p for p in self.visible_projects(workspace, member)}
        grouped = set()
        teams = []
        for team in ProjectTeam.objects.filter(workspace=workspace):
            projects = _links(team, visible)
            grouped.update(p.id for p in projects)
            if projects or member.role >= ADMIN:
                teams.append(_team_payload(team, projects))
        ungrouped = [_project_payload(p) for p in visible.values() if p.id not in grouped]
        return Response({"teams": teams, "ungrouped_projects": ungrouped, "can_manage": member.role >= ADMIN})

    @transaction.atomic
    def post(self, request, slug):
        workspace, member = self.workspace_member(slug)
        self.require_admin(member)
        name = _clean_name(request.data)
        if ProjectTeam.objects.filter(workspace=workspace, name__iexact=name).exists():
            raise ValidationError({"name": "A team with this name already exists."})
        last = ProjectTeam.objects.filter(workspace=workspace).order_by("-sort_order").first()
        team = ProjectTeam.objects.create(
            workspace=workspace,
            name=name,
            description=str(request.data.get("description", ""))[:2000],
            sort_order=(last.sort_order + 1000) if last else 65535,
        )
        _set_projects(workspace, team, request.data.get("project_ids", []))
        visible = {p.id: p for p in self.visible_projects(workspace, member)}
        return Response(_team_payload(team, _links(team, visible)), status=status.HTTP_201_CREATED)


class TeamDetailView(BaseTeamView):
    def get_team(self, workspace, pk):
        team = ProjectTeam.objects.filter(workspace=workspace, pk=pk).first()
        if team is None:
            raise NotFound("Team not found")
        return team

    def get(self, request, slug, pk):
        workspace, member = self.workspace_member(slug)
        team = self.get_team(workspace, pk)
        visible = {p.id: p for p in self.visible_projects(workspace, member)}
        projects = _links(team, visible)
        if not projects and member.role < ADMIN:
            raise NotFound("Team not found")
        return Response(_team_payload(team, projects))

    @transaction.atomic
    def patch(self, request, slug, pk):
        workspace, member = self.workspace_member(slug)
        self.require_admin(member)
        team = self.get_team(workspace, pk)
        if "name" in request.data:
            name = _clean_name(request.data, team.name)
            if ProjectTeam.objects.filter(workspace=workspace, name__iexact=name).exclude(pk=team.pk).exists():
                raise ValidationError({"name": "A team with this name already exists."})
            team.name = name
        if "description" in request.data:
            team.description = str(request.data["description"])[:2000]
        if "sort_order" in request.data:
            try:
                team.sort_order = float(request.data["sort_order"])
            except (TypeError, ValueError):
                raise ValidationError({"sort_order": "Expected a number."})
        team.save()
        if "project_ids" in request.data:
            _set_projects(workspace, team, request.data["project_ids"])
        visible = {p.id: p for p in self.visible_projects(workspace, member)}
        return Response(_team_payload(team, _links(team, visible)))

    @transaction.atomic
    def delete(self, request, slug, pk):
        workspace, member = self.workspace_member(slug)
        self.require_admin(member)
        team = self.get_team(workspace, pk)
        ProjectTeamLink.objects.filter(team=team).delete()
        team.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
