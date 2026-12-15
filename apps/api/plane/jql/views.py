# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""JQL search, CSV export, autocomplete, field metadata, and saved filters API."""

import csv
from uuid import UUID

from django.core.exceptions import ObjectDoesNotExist
from django.db.models import Exists, OuterRef, Prefetch, Q
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from plane.agile.models import ACTIVE, PLANNED
from plane.agile.services import derive_status
from plane.app.views.base import TimezoneMixin
from plane.authentication.session import BaseSessionAuthentication
from plane.db.models import (
    Cycle,
    CycleIssue,
    Issue,
    IssueAssignee,
    IssueType,
    Label,
    Project,
    ProjectMember,
    State,
    User,
    Workspace,
    WorkspaceMember,
)
from plane.jql.compiler import MEMBER_ROLE, compile_jql
from plane.jql.errors import JqlError
from plane.jql.fields import FIELD_SPECS, FUNCTIONS, resolve_field
from plane.jql.models import FilterFavourite, SavedFilter
from plane.workitems.models import RESOLUTIONS, Component, IssueRelease, Release
from plane.roles.services import exclude_hidden_jql_fields

MAX_RESULTS_LIMIT = 200
DEFAULT_PAGE_SIZE = 50
MAX_EXPORT_ROWS = 5000


def _csv_safe(value):
    """Neutralise spreadsheet formula injection from user-supplied strings."""
    text = str(value or "")
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _pick_sprint(cycle_issues, now):
    if not cycle_issues:
        return None
    ranked = []
    for ci in cycle_issues:
        c = ci.cycle
        st = derive_status(c, getattr(c, "sprint_state", None), now)
        rank = 0 if st == ACTIVE else 1 if st == PLANNED else 2
        ranked.append((rank, -(c.created_at.timestamp() if c.created_at else 0), c, st))
    ranked.sort(key=lambda r: (r[0], r[1]))
    _, _, cycle, st = ranked[0]
    return {"id": str(cycle.id), "name": cycle.name, "status": st}


def _issue_payload(issue, now):
    try:
        extra = issue.wi_extra
    except ObjectDoesNotExist:
        extra = None

    reporter_id = (
        str(extra.reporter_id)
        if extra and extra.reporter_id
        else (str(issue.created_by_id) if issue.created_by_id else None)
    )
    assignees = getattr(issue, "_jql_assignees", [])
    cycles = getattr(issue, "_jql_cycles", [])
    fix_versions = getattr(issue, "_jql_fix_versions", [])

    return {
        "id": str(issue.id),
        "key": f"{issue.project.identifier}-{issue.sequence_id}",
        "project_id": str(issue.project_id),
        "name": issue.name,
        "type_id": str(issue.type_id) if issue.type_id else None,
        "state": (
            {
                "id": str(issue.state.id),
                "name": issue.state.name,
                "group": issue.state.group,
                "color": issue.state.color,
            }
            if issue.state
            else None
        ),
        "priority": issue.priority,
        "assignee_ids": [str(a.assignee_id) for a in assignees],
        "reporter_id": reporter_id,
        "created_at": issue.created_at.isoformat(),
        "updated_at": issue.updated_at.isoformat(),
        "target_date": issue.target_date.isoformat() if issue.target_date else None,
        "sprint": _pick_sprint(cycles, now),
        "fix_versions": [{"id": str(ir.version_id), "name": ir.version.name} for ir in fix_versions],
    }


def _filter_payload(f: SavedFilter, user, is_fav: bool | None = None):
    fav = getattr(f, "_is_fav", None) if is_fav is None else is_fav
    return {
        "id": str(f.id),
        "workspace_id": str(f.workspace_id),
        "project_id": str(f.project_id) if f.project_id else None,
        "owner": {
            "id": str(f.owner_id),
            "display_name": f.owner.display_name,
            "email": f.owner.email,
        },
        "is_owner": f.owner_id == user.id,
        "name": f.name,
        "jql": f.jql,
        "description": f.description,
        "shared": f.shared,
        "columns": f.columns if isinstance(f.columns, list) else [],
        "is_favourite": bool(fav),
        "created_at": f.created_at.isoformat(),
        "updated_at": f.updated_at.isoformat(),
    }



class BaseJqlView(TimezoneMixin, APIView):
    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def workspace_member(self, slug):
        workspace = Workspace.objects.filter(slug=slug).first()
        member = (
            WorkspaceMember.objects.filter(
                workspace=workspace, member=self.request.user, is_active=True
            ).first()
            if workspace
            else None
        )
        if member is None or member.role < MEMBER_ROLE:
            raise NotFound()
        return workspace, member

    def visible_projects(self, workspace):
        return list(
            ProjectMember.objects.filter(
                workspace=workspace,
                member=self.request.user,
                is_active=True,
                role__gte=MEMBER_ROLE,
                project__archived_at__isnull=True,
                project__deleted_at__isnull=True,
            ).values_list("project_id", flat=True)
        )


class JqlSearchView(BaseJqlView):
    """POST {jql, start_at, max_results, fields?} -> paginated work items matching the JQL."""

    def post(self, request, slug):
        workspace, _ = self.workspace_member(slug)
        visible_ids = self.visible_projects(workspace)

        jql = str(request.data.get("jql") or "")
        try:
            start_at = int(request.data.get("start_at", 0))
            max_results = int(request.data.get("max_results", DEFAULT_PAGE_SIZE))
        except (TypeError, ValueError):
            raise ValidationError({"detail": "start_at and max_results must be integers."})

        if start_at < 0:
            start_at = 0
        if max_results < 1:
            max_results = 1
        if max_results > MAX_RESULTS_LIMIT:
            max_results = MAX_RESULTS_LIMIT

        now = timezone.now()
        try:
            compiled = compile_jql(
                jql,
                workspace,
                request.user,
                now=now,
                tz=timezone.get_current_timezone(),
                visible_project_ids=visible_ids,
            )
        except JqlError as exc:
            return Response(exc.to_dict(), status=status.HTTP_400_BAD_REQUEST)
        # Fork: a field hidden for this person must not be usable to sort or filter (plane.roles)
        compiled.queryset = exclude_hidden_jql_fields(compiled, request.user)

        total = compiled.queryset.count()
        qs = (
            compiled.queryset.select_related("project", "state", "wi_extra")
            .prefetch_related(
                Prefetch(
                    "issue_assignee",
                    queryset=IssueAssignee.objects.all(),
                    to_attr="_jql_assignees",
                ),
                Prefetch(
                    "issue_cycle",
                    queryset=CycleIssue.objects.select_related("cycle", "cycle__sprint_state"),
                    to_attr="_jql_cycles",
                ),
                Prefetch(
                    "wi_versions",
                    queryset=IssueRelease.objects.filter(kind=IssueRelease.FIX).select_related("version"),
                    to_attr="_jql_fix_versions",
                ),
            )[start_at : start_at + max_results]
        )
        rows = list(qs)

        return Response(
            {
                "total": total,
                "start_at": start_at,
                "max_results": max_results,
                "issues": [_issue_payload(issue, now) for issue in rows],
            }
        )


class JqlExportCsvView(BaseJqlView):
    """GET ?jql=... -> CSV export with spreadsheet formula injection neutralised."""

    def get(self, request, slug):
        workspace, _ = self.workspace_member(slug)
        visible_ids = self.visible_projects(workspace)
        jql = request.query_params.get("jql") or ""
        now = timezone.now()
        tz = timezone.get_current_timezone()

        try:
            compiled = compile_jql(
                jql,
                workspace,
                request.user,
                now=now,
                tz=tz,
                visible_project_ids=visible_ids,
            )
        except JqlError as exc:
            return Response(exc.to_dict(), status=status.HTTP_400_BAD_REQUEST)
        # Fork: a field hidden for this person must not be usable to sort or filter (plane.roles)
        compiled.queryset = exclude_hidden_jql_fields(compiled, request.user)

        issues = list(
            compiled.queryset.select_related(
                "project", "state", "type", "created_by", "wi_extra", "wi_extra__reporter"
            ).prefetch_related(
                Prefetch(
                    "issue_assignee",
                    queryset=IssueAssignee.objects.select_related("assignee"),
                    to_attr="_jql_assignees",
                ),
                Prefetch(
                    "issue_cycle",
                    queryset=CycleIssue.objects.select_related("cycle", "cycle__sprint_state"),
                    to_attr="_jql_cycles",
                ),
                Prefetch(
                    "wi_versions",
                    queryset=IssueRelease.objects.filter(kind=IssueRelease.FIX).select_related("version"),
                    to_attr="_jql_fix_versions",
                ),
            )[:MAX_EXPORT_ROWS]
        )

        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="jql-issues.csv"'
        writer = csv.writer(response)
        writer.writerow(
            [
                "Key",
                "Type",
                "Summary",
                "Status",
                "Priority",
                "Assignees",
                "Reporter",
                "Resolution",
                "Sprint",
                "Fix Versions",
                "Due Date",
                "Created",
                "Updated",
            ]
        )
        for issue in issues:
            try:
                extra = issue.wi_extra
            except ObjectDoesNotExist:
                extra = None
            reporter_user = (extra.reporter if extra and extra.reporter else issue.created_by)
            assignees = ", ".join(
                a.assignee.display_name or a.assignee.email or ""
                for a in getattr(issue, "_jql_assignees", [])
                if a.assignee
            )
            sprint = _pick_sprint(getattr(issue, "_jql_cycles", []), now)
            fix_versions = ", ".join(
                ir.version.name for ir in getattr(issue, "_jql_fix_versions", []) if ir.version
            )
            writer.writerow(
                [
                    _csv_safe(f"{issue.project.identifier}-{issue.sequence_id}"),
                    _csv_safe(issue.type.name if issue.type else ""),
                    _csv_safe(issue.name),
                    _csv_safe(issue.state.name if issue.state else ""),
                    _csv_safe(issue.priority),
                    _csv_safe(assignees),
                    _csv_safe(reporter_user.display_name or reporter_user.email if reporter_user else ""),
                    _csv_safe(extra.resolution if extra and extra.resolution else "Unresolved"),
                    _csv_safe(sprint["name"] if sprint else ""),
                    _csv_safe(fix_versions),
                    issue.target_date.isoformat() if issue.target_date else "",
                    timezone.localtime(issue.created_at, tz).isoformat(),
                    timezone.localtime(issue.updated_at, tz).isoformat(),
                ]
            )
        return response


class JqlFieldsView(BaseJqlView):
    """GET -> field definitions, operators, and JQL functions for the editor."""

    def get(self, request, slug):
        self.workspace_member(slug)
        return Response(
            {
                "fields": [
                    {
                        "name": f.name,
                        "label": f.label,
                        "type": f.field_type,
                        "operators": list(f.operators),
                        "aliases": list(f.aliases),
                        "sortable": f.sortable,
                    }
                    for f in FIELD_SPECS
                ],
                "functions": list(FUNCTIONS),
                "keywords": ["AND", "OR", "NOT", "IN", "NOT IN", "IS EMPTY", "IS NOT EMPTY", "ORDER BY", "ASC", "DESC"],
            }
        )


class JqlAutocompleteView(BaseJqlView):
    """GET ?field=status&q=in -> value suggestions for the JQL editor."""

    LIMIT = 20

    def get(self, request, slug):
        workspace, _ = self.workspace_member(slug)
        visible_ids = self.visible_projects(workspace)
        raw_field = (request.query_params.get("field") or "").strip()
        q = (request.query_params.get("q") or "").strip()
        spec = resolve_field(raw_field)
        if spec is None:
            return Response({"results": []})

        results = self._suggest(spec.name, q, workspace, visible_ids)
        return Response({"results": results[: self.LIMIT]})

    def _suggest(self, field: str, q: str, workspace, visible_ids):
        ql = q.lower()

        if field == "project":
            rows = Project.objects.filter(workspace=workspace, id__in=visible_ids)
            if q:
                rows = rows.filter(Q(identifier__icontains=q) | Q(name__icontains=q))
            return [
                {"value": p.identifier, "label": f"{p.identifier} — {p.name}", "meta": "project"}
                for p in rows.order_by("identifier")[: self.LIMIT]
            ]

        if field == "status":
            names = (
                State.objects.filter(workspace=workspace, project_id__in=visible_ids)
                .filter(name__icontains=q if q else "")
                .values_list("name", flat=True)
                .distinct()
                .order_by("name")[: self.LIMIT]
            )
            return [{"value": n, "label": n} for n in names]

        if field == "statusCategory":
            cats = ["To Do", "In Progress", "Done", "Backlog", "Cancelled"]
            return [{"value": c, "label": c} for c in cats if not ql or ql in c.lower()]

        if field == "priority":
            items = [
                ("urgent", "Urgent (Highest)"),
                ("high", "High"),
                ("medium", "Medium"),
                ("low", "Low"),
                ("none", "None (Lowest)"),
            ]
            return [
                {"value": v, "label": lbl}
                for v, lbl in items
                if not ql or ql in v or ql in lbl.lower()
            ]

        if field == "type":
            names = (
                IssueType.objects.filter(workspace=workspace, is_active=True)
                .filter(name__icontains=q if q else "")
                .values_list("name", flat=True)
                .distinct()
                .order_by("name")[: self.LIMIT]
            )
            return [{"value": n, "label": n} for n in names]

        if field in ("assignee", "reporter", "creator", "watcher"):
            out = []
            for fn in ("currentUser()", 'membersOf("")'):
                if not ql or ql in fn.lower():
                    out.append({"value": fn, "label": fn, "meta": "function"})
            users = (
                User.objects.filter(
                    member_workspace__workspace=workspace,
                    member_workspace__is_active=True,
                    member_workspace__deleted_at__isnull=True,
                )
                .filter(
                    Q(display_name__icontains=q) | Q(email__icontains=q) if q else Q()
                )
                .distinct()
                .order_by("display_name")[: self.LIMIT]
            )
            for u in users:
                val = u.display_name or (u.email.split("@")[0] if u.email else u.username)
                out.append({"value": val, "label": f"{val} ({u.email})" if u.email else val, "meta": "user"})
            return out

        if field == "labels":
            names = (
                Label.objects.filter(workspace=workspace)
                .filter(Q(project_id__in=visible_ids) | Q(project__isnull=True))
                .filter(name__icontains=q if q else "")
                .values_list("name", flat=True)
                .distinct()
                .order_by("name")[: self.LIMIT]
            )
            return [{"value": n, "label": n} for n in names]

        if field == "sprint":
            out = []
            for fn in ("openSprints()", "closedSprints()", "futureSprints()"):
                if not ql or ql in fn.lower():
                    out.append({"value": fn, "label": fn, "meta": "function"})
            cycles = (
                Cycle.objects.filter(workspace=workspace, project_id__in=visible_ids)
                .filter(name__icontains=q if q else "")
                .select_related("project")
                .order_by("-created_at")[: self.LIMIT]
            )
            for c in cycles:
                out.append({"value": c.name, "label": f"{c.name} ({c.project.identifier})", "meta": "sprint"})
            return out

        if field in ("fixVersion", "affectedVersion"):
            rels = (
                Release.objects.filter(workspace=workspace, project_id__in=visible_ids)
                .filter(name__icontains=q if q else "")
                .values_list("name", flat=True)
                .distinct()
                .order_by("name")[: self.LIMIT]
            )
            return [{"value": r, "label": r} for r in rels]

        if field == "component":
            comps = (
                Component.objects.filter(workspace=workspace, project_id__in=visible_ids)
                .filter(name__icontains=q if q else "")
                .values_list("name", flat=True)
                .distinct()
                .order_by("name")[: self.LIMIT]
            )
            return [{"value": c, "label": c} for c in comps]

        if field == "resolution":
            items = ["Unresolved", *RESOLUTIONS]
            return [{"value": r, "label": r} for r in items if not ql or ql in r.lower()]

        if field in ("created", "updated", "resolved", "due"):
            presets = [
                "now()",
                "startOfDay()",
                "startOfDay(-1)",
                "endOfDay()",
                "startOfWeek()",
                "startOfMonth()",
                "-1d",
                "-7d",
                "-2w",
            ]
            return [{"value": p, "label": p, "meta": "date"} for p in presets if not ql or ql in p.lower()]

        if field in ("key", "parent", "epic"):
            issues = (
                Issue.issue_objects.filter(workspace=workspace, project_id__in=visible_ids)
                .select_related("project")
                .order_by("-updated_at")
            )
            if q:
                issues = issues.filter(Q(name__icontains=q) | Q(project__identifier__icontains=q))
            return [
                {
                    "value": f"{i.project.identifier}-{i.sequence_id}",
                    "label": f"{i.project.identifier}-{i.sequence_id} · {i.name}",
                }
                for i in issues[: self.LIMIT]
            ]

        return []


def _visible_filters_qs(workspace, user, visible_project_ids):
    return SavedFilter.objects.filter(workspace=workspace).filter(
        Q(owner=user)
        | Q(shared=SavedFilter.WORKSPACE)
        | Q(shared=SavedFilter.PROJECT, project_id__in=visible_project_ids)
    )


class SavedFilterListCreateView(BaseJqlView):
    """GET ?project=<id> lists visible filters; POST creates a saved filter."""

    def get(self, request, slug):
        workspace, _ = self.workspace_member(slug)
        visible_ids = self.visible_projects(workspace)
        qs = (
            _visible_filters_qs(workspace, request.user, visible_ids)
            .select_related("owner")
            .annotate(
                _is_fav=Exists(
                    FilterFavourite.objects.filter(
                        saved_filter=OuterRef("pk"),
                        user=request.user,
                        deleted_at__isnull=True,
                    )
                )
            )
        )
        project_param = request.query_params.get("project")
        if project_param:
            try:
                pid = UUID(project_param)
            except ValueError:
                raise ValidationError({"project": "Invalid project UUID."})
            qs = qs.filter(project_id=pid)

        return Response({"results": [_filter_payload(f, request.user) for f in qs]})

    def post(self, request, slug):
        workspace, _ = self.workspace_member(slug)
        visible_ids = self.visible_projects(workspace)
        data = request.data

        name = str(data.get("name") or "").strip()
        if not name:
            raise ValidationError({"name": "Filter name is required."})

        jql = str(data.get("jql") or "")
        try:
            compile_jql(jql, workspace, request.user, visible_project_ids=visible_ids)
        except JqlError as exc:
            return Response(exc.to_dict(), status=status.HTTP_400_BAD_REQUEST)

        shared = str(data.get("shared") or SavedFilter.PRIVATE)
        if shared not in (SavedFilter.PRIVATE, SavedFilter.PROJECT, SavedFilter.WORKSPACE):
            raise ValidationError({"shared": "Must be private, project, or workspace."})

        project_id = data.get("project_id") or data.get("project") or None
        project = None
        if project_id:
            try:
                pid = UUID(str(project_id))
            except ValueError:
                raise ValidationError({"project_id": "Invalid project UUID."})
            if pid not in visible_ids:
                raise PermissionDenied("You do not have member access to this project.")
            project = Project.objects.filter(id=pid, workspace=workspace).first()
            if project is None:
                raise ValidationError({"project_id": "Project not found in workspace."})

        if shared == SavedFilter.PROJECT and project is None:
            raise ValidationError({"project_id": "A project is required when sharing with a project."})

        columns = data.get("columns")
        if columns is None:
            columns = []
        if not isinstance(columns, list):
            raise ValidationError({"columns": "columns must be a list."})

        sf = SavedFilter(
            workspace=workspace,
            project=project,
            owner=request.user,
            name=name[:255],
            jql=jql,
            description=str(data.get("description") or ""),
            shared=shared,
            columns=columns,
        )
        sf.save(created_by_id=request.user.id)

        is_fav = bool(data.get("is_favourite", False))
        if is_fav:
            fav = FilterFavourite(saved_filter=sf, user=request.user)
            fav.save(created_by_id=request.user.id)

        return Response(_filter_payload(sf, request.user, is_fav=is_fav), status=status.HTTP_201_CREATED)


class SavedFilterDetailView(BaseJqlView):
    """GET / PATCH / DELETE a saved filter. Only the owner may edit or delete."""

    def get_filter(self, slug, pk, require_owner=False):
        workspace, _ = self.workspace_member(slug)
        visible_ids = self.visible_projects(workspace)
        sf = (
            _visible_filters_qs(workspace, self.request.user, visible_ids)
            .filter(pk=pk)
            .select_related("owner")
            .annotate(
                _is_fav=Exists(
                    FilterFavourite.objects.filter(
                        saved_filter=OuterRef("pk"),
                        user=self.request.user,
                        deleted_at__isnull=True,
                    )
                )
            )
            .first()
        )
        if sf is None:
            raise NotFound()
        if require_owner and sf.owner_id != self.request.user.id:
            raise PermissionDenied("Only the filter owner can modify or delete this filter.")
        return workspace, visible_ids, sf

    def get(self, request, slug, pk):
        _, _, sf = self.get_filter(slug, pk)
        return Response(_filter_payload(sf, request.user))

    def patch(self, request, slug, pk):
        workspace, visible_ids, sf = self.get_filter(slug, pk, require_owner=True)
        data = request.data

        if "name" in data:
            name = str(data.get("name") or "").strip()
            if not name:
                raise ValidationError({"name": "Filter name is required."})
            sf.name = name[:255]

        if "jql" in data:
            jql = str(data.get("jql") or "")
            try:
                compile_jql(jql, workspace, request.user, visible_project_ids=visible_ids)
            except JqlError as exc:
                return Response(exc.to_dict(), status=status.HTTP_400_BAD_REQUEST)
            sf.jql = jql

        if "description" in data:
            sf.description = str(data.get("description") or "")

        if "shared" in data:
            shared = str(data.get("shared") or SavedFilter.PRIVATE)
            if shared not in (SavedFilter.PRIVATE, SavedFilter.PROJECT, SavedFilter.WORKSPACE):
                raise ValidationError({"shared": "Must be private, project, or workspace."})
            sf.shared = shared

        if "project_id" in data or "project" in data:
            raw_pid = data.get("project_id") if "project_id" in data else data.get("project")
            if not raw_pid:
                sf.project = None
            else:
                try:
                    pid = UUID(str(raw_pid))
                except ValueError:
                    raise ValidationError({"project_id": "Invalid project UUID."})
                if pid not in visible_ids:
                    raise PermissionDenied("You do not have member access to this project.")
                sf.project = Project.objects.filter(id=pid, workspace=workspace).first()

        if sf.shared == SavedFilter.PROJECT and sf.project_id is None:
            raise ValidationError({"project_id": "A project is required when sharing with a project."})

        if "columns" in data:
            cols = data.get("columns")
            if not isinstance(cols, list):
                raise ValidationError({"columns": "columns must be a list."})
            sf.columns = cols

        sf.updated_by = request.user
        sf.save(disable_auto_set_user=True)
        return Response(_filter_payload(sf, request.user))

    def delete(self, request, slug, pk):
        _, _, sf = self.get_filter(slug, pk, require_owner=True)
        sf.delete(soft=False)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SavedFilterFavouriteView(BaseJqlView):
    """POST / DELETE to star or unstar a visible saved filter for the current user."""

    def _get_visible(self, slug, pk):
        workspace, _ = self.workspace_member(slug)
        visible_ids = self.visible_projects(workspace)
        sf = _visible_filters_qs(workspace, self.request.user, visible_ids).filter(pk=pk).first()
        if sf is None:
            raise NotFound()
        return sf

    def post(self, request, slug, pk):
        sf = self._get_visible(slug, pk)
        existing = FilterFavourite.objects.filter(saved_filter=sf, user=request.user).first()
        desired = request.data.get("is_favourite")
        if desired is None:
            make_fav = existing is None
        else:
            make_fav = bool(desired)

        if make_fav and existing is None:
            fav = FilterFavourite(saved_filter=sf, user=request.user)
            fav.save(created_by_id=request.user.id)
        elif not make_fav and existing is not None:
            existing.delete(soft=False)

        return Response({"id": str(sf.id), "is_favourite": make_fav})

    def delete(self, request, slug, pk):
        sf = self._get_visible(slug, pk)
        FilterFavourite.objects.filter(saved_filter=sf, user=request.user).delete(soft=False)
        return Response({"id": str(sf.id), "is_favourite": False})
