# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Checklists API: checklists, items, drag-reorder, bulk progress, and templates."""

import uuid

from django.db import transaction
from django.db.models import Max, Prefetch, Q
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from plane.authentication.session import BaseSessionAuthentication
from plane.checklists.models import Checklist, ChecklistItem, ChecklistTemplate
from plane.checklists.services import bulk_progress, incomplete_mandatory, progress
from plane.db.models import Issue, IssueActivity, ProjectMember, WorkspaceMember
from plane.workitems.activity import record_activity

MEMBER = 15
MAX_NAME = 255
MAX_ITEM_TEXT = 1000


def _user_payload(user):
    if user is None:
        return None
    return {
        "id": str(user.id),
        "display_name": user.display_name,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "avatar_url": user.avatar_url,
    }


def _item_payload(item):
    return {
        "id": str(item.id),
        "checklist": str(item.checklist_id),
        "issue": str(item.issue_id),
        "project": str(item.project_id),
        "text": item.text,
        "is_checked": item.is_checked,
        "checked_by": _user_payload(item.checked_by),
        "checked_at": item.checked_at.isoformat() if item.checked_at else None,
        "is_mandatory": item.is_mandatory,
        "assignee": _user_payload(item.assignee),
        "assignee_id": str(item.assignee_id) if item.assignee_id else None,
        "due_date": item.due_date.isoformat() if item.due_date else None,
        "sort_order": item.sort_order,
        "status": item.status,
        "created_at": item.created_at.isoformat(),
        "updated_at": item.updated_at.isoformat(),
    }


def _checklist_payload(checklist, items=None):
    item_list = list(items if items is not None else checklist.items.select_related("assignee", "checked_by"))
    done = sum(1 for item in item_list if item.is_checked)
    return {
        "id": str(checklist.id),
        "issue": str(checklist.issue_id),
        "project": str(checklist.project_id),
        "name": checklist.name,
        "sort_order": checklist.sort_order,
        "items": [_item_payload(item) for item in item_list],
        "progress": {"done": done, "total": len(item_list)},
        "created_at": checklist.created_at.isoformat(),
        "updated_at": checklist.updated_at.isoformat(),
    }


def _template_payload(template):
    return {
        "id": str(template.id),
        "name": template.name,
        "project": str(template.project_id) if template.project_id else None,
        "is_workspace": template.project_id is None,
        "items": template.items,
        "created_at": template.created_at.isoformat(),
        "updated_at": template.updated_at.isoformat(),
    }


def _parse_uuid(raw, key):
    try:
        return uuid.UUID(str(raw))
    except (TypeError, ValueError):
        raise ValidationError({key: f"Invalid id: {raw}"})


def _parse_name(data, key="name", default=None, required=True):
    raw = data.get(key)
    if raw is None and default is not None:
        return default
    value = str(raw or "").strip()
    if required and not value:
        raise ValidationError({key: "Name is required."})
    if len(value) > MAX_NAME:
        raise ValidationError({key: f"At most {MAX_NAME} characters."})
    return value


def _parse_date(data, key="due_date"):
    raw = data.get(key)
    if raw in (None, ""):
        return None
    parsed = parse_date(str(raw)[:10])
    if parsed is None:
        raise ValidationError({key: "Use YYYY-MM-DD."})
    return parsed


def _parse_sort_order(raw, default=None):
    if raw is None:
        return default
    try:
        return float(raw)
    except (TypeError, ValueError):
        raise ValidationError({"sort_order": "Expected a number."})


def _project_assignee(workspace, project_id, raw_id, key="assignee_id"):
    if raw_id in (None, ""):
        return None
    uid = _parse_uuid(raw_id, key)
    member = (
        ProjectMember.objects.filter(
            workspace=workspace,
            project_id=project_id,
            member_id=uid,
            is_active=True,
        )
        .select_related("member")
        .first()
    )
    if member is None or member.member is None:
        raise ValidationError({key: "Assignee must be an active member of this project."})
    return member.member


def _normalize_template_items(raw_items):
    if not isinstance(raw_items, list) or len(raw_items) == 0:
        raise ValidationError({"items": "Provide at least one checklist item."})
    normalized = []
    for entry in raw_items:
        if isinstance(entry, str):
            text = entry.strip()
            is_mandatory = False
            item_status = ChecklistItem.OPEN
        elif isinstance(entry, dict):
            text = str(entry.get("text") or "").strip()
            is_mandatory = bool(entry.get("is_mandatory", False))
            item_status = str(entry.get("status") or ChecklistItem.OPEN)
            if item_status not in ChecklistItem.VALID_STATUSES:
                raise ValidationError({"items": f"Invalid status: {item_status}"})
        else:
            raise ValidationError({"items": "Each template item must be a string or object with text."})
        if not text:
            continue
        if len(text) > MAX_ITEM_TEXT:
            raise ValidationError({"items": f"Each item can be at most {MAX_ITEM_TEXT} characters."})
        normalized.append({"text": text, "is_mandatory": is_mandatory, "status": item_status})
    if not normalized:
        raise ValidationError({"items": "Provide at least one non-empty checklist item."})
    return normalized


def _record_checklist_activity(issue, actor, item, checked):
    old_val = f"Unchecked: {item.text}" if checked else f"Checked: {item.text}"
    new_val = f"Checked: {item.text}" if checked else f"Unchecked: {item.text}"
    IssueActivity.objects.create(
        issue=issue,
        project_id=issue.project_id,
        workspace_id=issue.workspace_id,
        actor=actor,
        verb="updated",
        field="checklist",
        old_value=old_val,
        new_value=new_val,
        comment="updated the checklist",
        epoch=int(timezone.now().timestamp()),
    )


class BaseChecklistView(APIView):
    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def project_member(self, slug, project_id):
        """Require active workspace + project membership with role >= MEMBER (15); otherwise 404."""
        member = (
            ProjectMember.objects.filter(
                project_id=project_id,
                workspace__slug=slug,
                member=self.request.user,
                is_active=True,
                role__gte=MEMBER,
                project__archived_at__isnull=True,
            )
            .select_related("project", "workspace")
            .first()
        )
        if member is None:
            raise NotFound()
        has_ws = WorkspaceMember.objects.filter(
            workspace=member.workspace,
            member=self.request.user,
            is_active=True,
        ).exists()
        if not has_ws:
            raise NotFound()
        return member.workspace, member.project, member

    def get_issue(self, slug, project_id, issue_id):
        workspace, project, member = self.project_member(slug, project_id)
        issue = Issue.issue_objects.filter(id=issue_id, project=project, workspace=workspace).first()
        if issue is None:
            raise NotFound()
        return workspace, project, member, issue


class IssueChecklistListView(BaseChecklistView):
    def get(self, request, slug, project_id, issue_id):
        _, _, _, issue = self.get_issue(slug, project_id, issue_id)
        items_qs = ChecklistItem.objects.select_related("assignee", "checked_by").order_by("sort_order", "created_at")
        checklists = list(
            Checklist.objects.filter(issue=issue).prefetch_related(Prefetch("items", queryset=items_qs))
        )
        results = [_checklist_payload(cl, cl.items.all()) for cl in checklists]
        total = sum(r["progress"]["total"] for r in results)
        done = sum(r["progress"]["done"] for r in results)
        mand_incomplete = sum(
            1 for r in results for item in r["items"] if item["is_mandatory"] and not item["is_checked"]
        )
        return Response(
            {
                "results": results,
                "progress": {"done": done, "total": total},
                "incomplete_mandatory": mand_incomplete,
            }
        )

    def post(self, request, slug, project_id, issue_id):
        _, project, _, issue = self.get_issue(slug, project_id, issue_id)
        name = _parse_name(request.data, default="Checklist", required=True)
        sort_order = _parse_sort_order(request.data.get("sort_order"))
        if sort_order is None:
            max_order = Checklist.objects.filter(issue=issue).aggregate(m=Max("sort_order"))["m"]
            sort_order = (max_order + 1000.0) if max_order is not None else 1000.0
        checklist = Checklist.objects.create(
            issue=issue,
            project=project,
            name=name,
            sort_order=sort_order,
            created_by_id=request.user.id,
        )
        return Response(_checklist_payload(checklist, []), status=status.HTTP_201_CREATED)


class ChecklistDetailView(BaseChecklistView):
    def get_checklist(self, slug, project_id, pk):
        workspace, project, _ = self.project_member(slug, project_id)
        checklist = (
            Checklist.objects.filter(id=pk, project=project, workspace=workspace, issue__deleted_at__isnull=True)
            .select_related("issue")
            .first()
        )
        if checklist is None:
            raise NotFound()
        return checklist

    def patch(self, request, slug, project_id, pk):
        checklist = self.get_checklist(slug, project_id, pk)
        if "name" in request.data:
            checklist.name = _parse_name(request.data, required=True)
        if "sort_order" in request.data:
            checklist.sort_order = _parse_sort_order(request.data.get("sort_order"), checklist.sort_order)
        checklist.updated_by = request.user
        checklist.save()
        items = ChecklistItem.objects.filter(checklist=checklist).select_related("assignee", "checked_by")
        return Response(_checklist_payload(checklist, items))

    @transaction.atomic
    def delete(self, request, slug, project_id, pk):
        checklist = self.get_checklist(slug, project_id, pk)
        issue = checklist.issue
        # Hard-delete so async Celery soft-delete is not required for immediate progress accuracy.
        ChecklistItem.all_objects.filter(checklist=checklist).delete()
        checklist.delete(soft=False)
        return Response(
            {
                "progress": progress(issue),
                "incomplete_mandatory": incomplete_mandatory(issue),
            }
        )


class ChecklistItemCreateView(BaseChecklistView):
    @transaction.atomic
    def post(self, request, slug, project_id, checklist_id):
        workspace, project, _ = self.project_member(slug, project_id)
        checklist = (
            Checklist.objects.filter(
                id=checklist_id,
                project=project,
                workspace=workspace,
                issue__deleted_at__isnull=True,
            )
            .select_related("issue")
            .first()
        )
        if checklist is None:
            raise NotFound()

        raw_text = request.data.get("text")
        if raw_text is None or not isinstance(raw_text, str):
            raise ValidationError({"text": "Text is required."})
        lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
        if not lines:
            raise ValidationError({"text": "Text cannot be empty."})
        for line in lines:
            if len(line) > MAX_ITEM_TEXT:
                raise ValidationError({"text": f"Each item can be at most {MAX_ITEM_TEXT} characters."})

        is_mandatory = bool(request.data.get("is_mandatory", False))
        raw_assignee = request.data.get("assignee_id", request.data.get("assignee"))
        assignee = _project_assignee(workspace, project.id, raw_assignee)
        due_date = _parse_date(request.data)
        item_status = str(request.data.get("status") or ChecklistItem.OPEN)
        if item_status not in ChecklistItem.VALID_STATUSES:
            raise ValidationError({"status": "Use open, in_progress, done, skipped, or blocked."})
        is_checked = bool(request.data.get("is_checked", item_status == ChecklistItem.DONE))
        if is_checked and item_status == ChecklistItem.OPEN:
            item_status = ChecklistItem.DONE

        max_order = ChecklistItem.objects.filter(checklist=checklist).aggregate(m=Max("sort_order"))["m"]
        base_order = (max_order + 1000.0) if max_order is not None else 1000.0
        now = timezone.now()

        created = []
        for idx, line in enumerate(lines):
            created.append(
                ChecklistItem(
                    checklist=checklist,
                    issue=checklist.issue,
                    project=project,
                    workspace=workspace,
                    text=line,
                    is_checked=is_checked,
                    checked_by=request.user if is_checked else None,
                    checked_at=now if is_checked else None,
                    is_mandatory=is_mandatory,
                    assignee=assignee,
                    due_date=due_date,
                    sort_order=base_order + idx * 1000.0,
                    status=item_status,
                    created_by=request.user,
                )
            )
        ChecklistItem.objects.bulk_create(created)

        for item in created:
            record_activity(
                checklist.issue,
                request.user,
                "checklist",
                "",
                item.text,
                verb="created",
                comment="added a checklist item",
            )
        if is_checked:
            for item in created:
                _record_checklist_activity(checklist.issue, request.user, item, True)

        return Response(
            {
                "items": [_item_payload(item) for item in created],
                "progress": progress(checklist.issue),
                "incomplete_mandatory": incomplete_mandatory(checklist.issue),
            },
            status=status.HTTP_201_CREATED,
        )


class ChecklistItemDetailView(BaseChecklistView):
    def get_item(self, slug, project_id, pk):
        workspace, project, _ = self.project_member(slug, project_id)
        item = (
            ChecklistItem.objects.filter(
                id=pk,
                project=project,
                workspace=workspace,
                checklist__deleted_at__isnull=True,
                issue__deleted_at__isnull=True,
            )
            .select_related("issue", "assignee", "checked_by")
            .first()
        )
        if item is None:
            raise NotFound()
        return workspace, project, item

    @transaction.atomic
    def patch(self, request, slug, project_id, pk):
        workspace, project, item = self.get_item(slug, project_id, pk)
        data = request.data
        old_checked = item.is_checked

        if "text" in data:
            text = str(data.get("text") or "").strip()
            if not text:
                raise ValidationError({"text": "Text cannot be empty."})
            if len(text) > MAX_ITEM_TEXT:
                raise ValidationError({"text": f"At most {MAX_ITEM_TEXT} characters."})
            item.text = text

        if "is_mandatory" in data:
            item.is_mandatory = bool(data.get("is_mandatory"))

        if "assignee_id" in data or "assignee" in data:
            raw_assignee = data.get("assignee_id") if "assignee_id" in data else data.get("assignee")
            item.assignee = _project_assignee(workspace, project.id, raw_assignee)

        if "due_date" in data:
            item.due_date = _parse_date(data)

        if "sort_order" in data:
            item.sort_order = _parse_sort_order(data.get("sort_order"), item.sort_order)

        has_checked = "is_checked" in data
        has_status = "status" in data

        if has_status:
            new_status = data.get("status") or ChecklistItem.OPEN
            if new_status not in ChecklistItem.VALID_STATUSES:
                raise ValidationError({"status": "Use open, in_progress, done, skipped, or blocked."})
            item.status = new_status

        if has_checked:
            item.is_checked = bool(data.get("is_checked"))
            if not has_status:
                if item.is_checked and item.status != ChecklistItem.SKIPPED:
                    item.status = ChecklistItem.DONE
                elif not item.is_checked and item.status == ChecklistItem.DONE:
                    item.status = ChecklistItem.OPEN
        elif has_status:
            if item.status == ChecklistItem.DONE:
                item.is_checked = True
            elif item.status in (ChecklistItem.OPEN, ChecklistItem.IN_PROGRESS, ChecklistItem.BLOCKED):
                item.is_checked = False

        if item.is_checked != old_checked:
            if item.is_checked:
                item.checked_by = request.user
                item.checked_at = timezone.now()
            else:
                item.checked_by = None
                item.checked_at = None

        item.updated_by = request.user
        item.save()

        if item.is_checked != old_checked:
            _record_checklist_activity(item.issue, request.user, item, item.is_checked)

        return Response(
            {
                "item": _item_payload(item),
                "progress": progress(item.issue),
                "incomplete_mandatory": incomplete_mandatory(item.issue),
            }
        )

    def delete(self, request, slug, project_id, pk):
        _, _, item = self.get_item(slug, project_id, pk)
        issue = item.issue
        record_activity(issue, request.user, "checklist", item.text, "", verb="deleted", comment="removed a checklist item")
        item.delete(soft=False)
        return Response(
            {
                "progress": progress(issue),
                "incomplete_mandatory": incomplete_mandatory(issue),
            }
        )


class ChecklistItemReorderView(BaseChecklistView):
    @transaction.atomic
    def post(self, request, slug, project_id):
        workspace, project, _ = self.project_member(slug, project_id)
        raw_ids = request.data.get("ids")
        if not isinstance(raw_ids, list) or not raw_ids:
            raise ValidationError({"ids": "Provide a non-empty list of item ids."})
        ordered_ids = list(dict.fromkeys(_parse_uuid(i, "ids") for i in raw_ids))

        items_by_id = {
            item.id: item
            for item in ChecklistItem.objects.filter(
                id__in=ordered_ids,
                project=project,
                workspace=workspace,
                checklist__deleted_at__isnull=True,
            )
        }
        if len(items_by_id) != len(ordered_ids):
            raise ValidationError({"ids": "One or more checklist items were not found in this project."})

        checklist_ids = {item.checklist_id for item in items_by_id.values()}
        if len(checklist_ids) > 1:
            raise ValidationError({"ids": "Items must belong to the same checklist."})

        now = timezone.now()
        to_update = []
        for idx, uid in enumerate(ordered_ids):
            item = items_by_id[uid]
            item.sort_order = float((idx + 1) * 1000)
            item.updated_by = request.user
            item.updated_at = now
            to_update.append(item)

        # Keep any unlisted items in the same checklist after the explicitly ordered ones.
        checklist_id = next(iter(checklist_ids))
        remaining = list(
            ChecklistItem.objects.filter(checklist_id=checklist_id).exclude(id__in=ordered_ids)
        )
        offset = (len(ordered_ids) + 1) * 1000
        for idx, item in enumerate(remaining):
            item.sort_order = float(offset + idx * 1000)
            item.updated_by = request.user
            item.updated_at = now
            to_update.append(item)

        ChecklistItem.objects.bulk_update(to_update, ["sort_order", "updated_by", "updated_at"])
        return Response({"ids": [str(uid) for uid in ordered_ids], "ok": True})


class ChecklistProgressView(BaseChecklistView):
    def get(self, request, slug, project_id):
        _, project, _ = self.project_member(slug, project_id)
        raw_param = request.query_params.get("issue_ids")
        issue_ids = None
        if raw_param is not None and raw_param.strip():
            parts = [p.strip() for p in raw_param.split(",") if p.strip()]
            issue_ids = [_parse_uuid(p, "issue_ids") for p in parts]
        return Response(bulk_progress(issue_ids=issue_ids, project_id=project.id))


class ChecklistTemplateListView(BaseChecklistView):
    def get(self, request, slug, project_id):
        workspace, project, _ = self.project_member(slug, project_id)
        templates = ChecklistTemplate.objects.filter(workspace=workspace).filter(
            Q(project=project) | Q(project__isnull=True)
        )
        return Response({"results": [_template_payload(t) for t in templates]})

    def post(self, request, slug, project_id):
        workspace, project, _ = self.project_member(slug, project_id)
        name = _parse_name(request.data, required=True)
        raw_items = request.data.get("items")
        if raw_items is None and request.data.get("checklist_id"):
            cid = _parse_uuid(request.data.get("checklist_id"), "checklist_id")
            checklist = Checklist.objects.filter(id=cid, project=project, workspace=workspace).first()
            if checklist is None:
                raise NotFound()
            raw_items = [
                {"text": i.text, "is_mandatory": i.is_mandatory, "status": ChecklistItem.OPEN}
                for i in ChecklistItem.objects.filter(checklist=checklist)
            ]
        items = _normalize_template_items(raw_items)
        is_workspace = bool(request.data.get("is_workspace")) or (
            "project" in request.data and request.data.get("project") is None
        )
        template = ChecklistTemplate.objects.create(
            workspace=workspace,
            project=None if is_workspace else project,
            name=name,
            items=items,
            created_by_id=request.user.id,
        )
        return Response(_template_payload(template), status=status.HTTP_201_CREATED)


class ChecklistTemplateDetailView(BaseChecklistView):
    def delete(self, request, slug, project_id, pk):
        workspace, project, _ = self.project_member(slug, project_id)
        template = (
            ChecklistTemplate.objects.filter(id=pk, workspace=workspace)
            .filter(Q(project=project) | Q(project__isnull=True))
            .first()
        )
        if template is None:
            raise NotFound()
        template.delete(soft=False)
        return Response({"deleted": True})


class ApplyChecklistTemplateView(BaseChecklistView):
    @transaction.atomic
    def post(self, request, slug, project_id, issue_id):
        workspace, project, _, issue = self.get_issue(slug, project_id, issue_id)
        template_id = _parse_uuid(request.data.get("template_id"), "template_id")
        template = (
            ChecklistTemplate.objects.filter(id=template_id, workspace=workspace)
            .filter(Q(project=project) | Q(project__isnull=True))
            .first()
        )
        if template is None:
            raise NotFound()

        checklist_id = request.data.get("checklist_id")
        if checklist_id:
            cid = _parse_uuid(checklist_id, "checklist_id")
            checklist = Checklist.objects.filter(id=cid, issue=issue, project=project).first()
            if checklist is None:
                raise NotFound()
            max_order = ChecklistItem.objects.filter(checklist=checklist).aggregate(m=Max("sort_order"))["m"]
            base_order = (max_order + 1000.0) if max_order is not None else 1000.0
            status_code = status.HTTP_200_OK
        else:
            name = _parse_name(request.data, key="checklist_name", default=template.name, required=True)
            max_list_order = Checklist.objects.filter(issue=issue).aggregate(m=Max("sort_order"))["m"]
            list_order = (max_list_order + 1000.0) if max_list_order is not None else 1000.0
            checklist = Checklist.objects.create(
                issue=issue,
                project=project,
                name=name,
                sort_order=list_order,
                created_by_id=request.user.id,
            )
            base_order = 1000.0
            status_code = status.HTTP_201_CREATED

        items_to_create = []
        for idx, entry in enumerate(template.items or []):
            if isinstance(entry, str):
                text = entry.strip()
                is_mandatory = False
                item_status = ChecklistItem.OPEN
            else:
                text = str(entry.get("text") or "").strip()
                is_mandatory = bool(entry.get("is_mandatory", False))
                item_status = str(entry.get("status") or ChecklistItem.OPEN)
                if item_status not in ChecklistItem.VALID_STATUSES:
                    item_status = ChecklistItem.OPEN
            if not text:
                continue
            items_to_create.append(
                ChecklistItem(
                    checklist=checklist,
                    issue=issue,
                    project=project,
                    workspace=workspace,
                    text=text[:MAX_ITEM_TEXT],
                    is_checked=False,
                    is_mandatory=is_mandatory,
                    sort_order=base_order + idx * 1000.0,
                    status=item_status if item_status != ChecklistItem.DONE else ChecklistItem.OPEN,
                    created_by=request.user,
                )
            )
        if items_to_create:
            ChecklistItem.objects.bulk_create(items_to_create)

        all_items = ChecklistItem.objects.filter(checklist=checklist).select_related("assignee", "checked_by")
        return Response(
            {
                "checklist": _checklist_payload(checklist, all_items),
                "progress": progress(issue),
                "incomplete_mandatory": incomplete_mandatory(issue),
            },
            status=status_code,
        )
