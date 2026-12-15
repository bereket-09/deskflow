# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Custom list sections: named, orderable boxes of work items kept per project, independent of status."""

# Django imports
from django.db import transaction
from django.db.models import Max

# Third party imports
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

# Module imports
from plane.agile import services
from plane.agile.models import ListSection, ListSectionItem
from plane.agile.views import BaseAgileView, _uuid, item_rows_payload
from plane.db.models import Issue

STEP = 65535
MAX_SECTIONS = 50


def _name(data):
    name = str(data.get("name") or "").strip()
    if not name or len(name) > 120:
        raise ValidationError({"name": "Give the section a name of up to 120 characters."})
    return name


def _between(rows, before_id, after_id, default_end=True):
    """Sort order that puts a row before/after a neighbour, else at the end. rows: ordered [(id, sort_order)]."""
    order = [(i, s) for i, s in rows]
    if before_id or after_id:
        target = before_id or after_id
        idx = next((n for n, (i, _) in enumerate(order) if i == target), None)
        if idx is None:
            raise ValidationError({"before_id": "That neighbour is not in this list."})
        if before_id:
            hi = order[idx][1]
            lo = order[idx - 1][1] if idx > 0 else hi - 2 * STEP
        else:
            lo = order[idx][1]
            hi = order[idx + 1][1] if idx + 1 < len(order) else lo + 2 * STEP
        return (lo + hi) / 2
    return (order[-1][1] + STEP) if order else STEP


def _unsectioned(project):
    placed = ListSectionItem.objects.filter(project=project).values("issue_id")
    return services.valid_issues(project.id).exclude(pk__in=placed)


class SectionListView(BaseAgileView):
    def get(self, request, slug, project_id):
        project = self.project_access(slug, project_id)
        sections = list(ListSection.objects.filter(project=project))
        placed = ListSectionItem.objects.filter(project=project, section__in=sections)
        by_section = {}
        for sid, iid in placed.order_by("sort_order").values_list("section_id", "issue_id"):
            by_section.setdefault(sid, []).append(iid)
        all_ids = [i for ids in by_section.values() for i in ids]
        rows = item_rows_payload(project, Issue.issue_objects.filter(pk__in=all_ids))["items"] if all_ids else []
        row_by_id = {r["id"]: r for r in rows}
        out = [
            {
                "id": str(s.id),
                "name": s.name,
                "sort_order": s.sort_order,
                "items": [row_by_id[str(i)] for i in by_section.get(s.id, []) if str(i) in row_by_id],
            }
            for s in sections
        ]
        free = _unsectioned(project).exclude(pk__in=all_ids)
        rest = item_rows_payload(project, free)
        return Response({"sections": out, "unsectioned": rest["items"], "unsectioned_count": rest["count"]})

    def post(self, request, slug, project_id):
        project = self.project_access(slug, project_id)
        if ListSection.objects.filter(project=project).count() >= MAX_SECTIONS:
            raise ValidationError({"name": f"A project can have up to {MAX_SECTIONS} sections."})
        last = ListSection.objects.filter(project=project).aggregate(m=Max("sort_order"))["m"]
        section = ListSection.objects.create(
            project=project, workspace_id=project.workspace_id, name=_name(request.data), sort_order=(last or 0) + STEP
        )
        return Response({"id": str(section.id), "name": section.name, "sort_order": section.sort_order, "items": []},
                        status=status.HTTP_201_CREATED)


class SectionDetailView(BaseAgileView):
    def _section(self, project, pk):
        section = ListSection.objects.filter(pk=pk, project=project).first()
        if section is None:
            raise NotFound()
        return section

    def patch(self, request, slug, project_id, pk):
        project = self.project_access(slug, project_id)
        section = self._section(project, pk)
        if "name" in request.data:
            section.name = _name(request.data)
        before = _uuid(request.data["before_id"], "before_id") if request.data.get("before_id") else None
        after = _uuid(request.data["after_id"], "after_id") if request.data.get("after_id") else None
        if before or after:
            others = [(s.id, s.sort_order) for s in ListSection.objects.filter(project=project).exclude(pk=section.pk)]
            section.sort_order = _between(others, before, after)
        section.save()
        return Response({"id": str(section.id), "name": section.name, "sort_order": section.sort_order})

    def delete(self, request, slug, project_id, pk):
        project = self.project_access(slug, project_id)
        section = self._section(project, pk)
        with transaction.atomic():
            for item in section.items.all():
                item.delete()
            section.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class SectionMoveView(BaseAgileView):
    """Put items into a section (or back to 'none'), before/after a neighbour."""

    def post(self, request, slug, project_id):
        project = self.project_access(slug, project_id)
        raw = request.data.get("issue_ids")
        if not isinstance(raw, list) or not raw or len(raw) > 500:
            raise ValidationError({"issue_ids": "Send between 1 and 500 work item ids."})
        ids = list(dict.fromkeys(_uuid(i, "issue_ids") for i in raw))
        valid = set(Issue.issue_objects.filter(project=project, pk__in=ids).values_list("pk", flat=True))
        if len(valid) != len(ids):
            raise ValidationError({"issue_ids": "Some work items are not in this project."})
        to = request.data.get("to")
        before = _uuid(request.data["before_id"], "before_id") if request.data.get("before_id") else None
        after = _uuid(request.data["after_id"], "after_id") if request.data.get("after_id") else None
        with transaction.atomic():
            if to == "none":
                ListSectionItem.objects.filter(project=project, issue_id__in=ids).delete()
                return Response({"moved": [str(i) for i in ids]})
            section = ListSection.objects.filter(pk=_uuid(to, "to"), project=project).first()
            if section is None:
                raise ValidationError({"to": "Pick a section of this project, or 'none'."})
            ListSectionItem.objects.filter(project=project, issue_id__in=ids).delete()
            rows = [(i, s) for i, s in section.items.values_list("issue_id", "sort_order")]
            base = _between(rows, before, after)
            # spread several items inside the gap that follows the base position
            for n, issue_id in enumerate(ids):
                ListSectionItem.objects.create(
                    project=project,
                    workspace_id=project.workspace_id,
                    section=section,
                    issue_id=issue_id,
                    sort_order=base + n * 0.001,
                )
        return Response({"moved": [str(i) for i in ids]})
