# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""API for work types, releases, components, resolution, environment, reporter and custom fields."""

import re
import uuid

from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from plane.authentication.session import BaseSessionAuthentication
from plane.db.models import Issue, IssueAssignee, IssueLabel, IssueType, ProjectMember, WorkspaceMember
from plane.roles import services as roles
from plane.workitems import types as wt
from plane.workitems.activity import record_activity, record_set_change
from plane.workitems.fields import validate_value
from plane.workitems.release_notes import build_release_notes
from plane.workitems.models import (
    RESOLUTIONS,
    Component,
    CustomField,
    CustomFieldValue,
    IssueComponent,
    IssueExtra,
    IssueRelease,
    Release,
)

ADMIN, MEMBER = 20, 15
MAX_NAME = 255


def _uuid_list(raw, key):
    if raw is None:
        return None
    if not isinstance(raw, list):
        raise ValidationError({key: "Expected a list of ids."})
    out = []
    for item in raw:
        try:
            out.append(uuid.UUID(str(item)))
        except ValueError:
            raise ValidationError({key: f"Not an id: {item}"})
    return list(dict.fromkeys(out))


def _name(data, key="name", required=True):
    value = (data.get(key) or "").strip()
    if required and not value:
        raise ValidationError({key: "Required."})
    if len(value) > MAX_NAME:
        raise ValidationError({key: f"At most {MAX_NAME} characters."})
    return value


def type_payload(t):
    return {
        "id": str(t.id),
        "name": t.name,
        "description": t.description,
        "icon": (t.logo_props or {}).get("icon", "task"),
        "color": (t.logo_props or {}).get("color", "#4BADE8"),
        "level": t.level,
        "is_epic": t.is_epic,
        "is_default": t.name == wt.DEFAULT_TYPE_NAME,
    }


def version_payload(v, counts=None):
    c = counts or {}
    return {
        "id": str(v.id),
        "name": v.name,
        "description": v.description,
        "start_date": v.start_date.isoformat() if v.start_date else None,
        "release_date": v.release_date.isoformat() if v.release_date else None,
        "released_at": v.released_at.isoformat() if v.released_at else None,
        "status": v.status,
        "sort_order": v.sort_order,
        "release_notes": v.release_notes,
        "issue_count": c.get("total", 0),
        "done_count": c.get("done", 0),
    }


def component_payload(c, count=0):
    return {
        "id": str(c.id),
        "name": c.name,
        "description": c.description,
        "lead_id": str(c.lead_id) if c.lead_id else None,
        "default_assignee_id": str(c.default_assignee_id) if c.default_assignee_id else None,
        "issue_count": count,
    }


def field_payload(f):
    return {
        "id": str(f.id),
        "name": f.name,
        "field_type": f.field_type,
        "description": f.description,
        "options": f.options,
        "sort_order": f.sort_order,
        "is_active": f.is_active,
        "type_ids": f.type_ids,
        "visible_to_customers": f.visible_to_customers,
    }


class BaseWorkItemView(APIView):
    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def project_member(self, slug, project_id, min_role=MEMBER, allow_guest=False):
        """The caller's ProjectMember; 404 when they cannot see the project, 403 when they lack the role.

        `allow_guest` lets a customer (project Guest) through to read the parts meant for customers."""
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
        if member is None or (member.role < MEMBER and not allow_guest):
            raise NotFound("Project not found.")
        if member.role < min_role and not allow_guest:
            raise PermissionDenied("Only project admins can change this.")
        return member

    def get_issue(self, project, issue_id):
        issue = Issue.issue_objects.filter(id=issue_id, project=project).select_related("type", "parent__type").first()
        if issue is None:
            raise NotFound("Work item not found.")
        return issue


def _version_counts(project):
    rows = (
        IssueRelease.objects.filter(project=project, kind=IssueRelease.FIX, issue__deleted_at__isnull=True)
        .values("version_id")
        .annotate(
            total=Count("issue_id", distinct=True),
            done=Count("issue_id", distinct=True, filter=Q(issue__state__group__in=["completed", "cancelled"])),
        )
    )
    return {r["version_id"]: r for r in rows}


class ProjectConfigView(BaseWorkItemView):
    """Everything the work item screens need about the project's Jira fields, in one request."""

    def get(self, request, slug, project_id):
        member = self.project_member(slug, project_id, allow_guest=True)
        project = member.project
        if member.role < MEMBER:
            # Customers get the work types, resolutions and the fields marked visible to customers
            return Response(
                {
                    "types": [type_payload(t) for t in wt.project_types(project)],
                    "versions": [],
                    "components": [],
                    "custom_fields": [
                        field_payload(f) for f in CustomField.objects.filter(project=project, visible_to_customers=True)
                    ],
                    "resolutions": RESOLUTIONS,
                }
            )
        counts = _version_counts(project)
        component_counts = dict(
            IssueComponent.objects.filter(project=project, issue__deleted_at__isnull=True)
            .values_list("component_id")
            .annotate(n=Count("issue_id", distinct=True))
        )
        return Response(
            {
                "types": [type_payload(t) for t in wt.project_types(project)],
                "versions": [version_payload(v, counts.get(v.id)) for v in Release.objects.filter(project=project)],
                "components": [
                    component_payload(c, component_counts.get(c.id, 0))
                    for c in Component.objects.filter(project=project)
                ],
                "custom_fields": [field_payload(f) for f in CustomField.objects.filter(project=project)],
                "resolutions": RESOLUTIONS,
            }
        )


class ProjectTypesView(BaseWorkItemView):
    """Enable a work type on the project (creating it in the workspace if needed)."""

    def post(self, request, slug, project_id):
        project = self.project_member(slug, project_id, ADMIN).project
        name = _name(request.data)
        wt.ensure_project_types(project)
        issue_type = wt.workspace_type(project.workspace, name)
        wt.enable_type(project, issue_type)
        return Response(type_payload(issue_type), status=status.HTTP_201_CREATED)


class VersionListView(BaseWorkItemView):
    def get(self, request, slug, project_id):
        project = self.project_member(slug, project_id).project
        counts = _version_counts(project)
        return Response([version_payload(v, counts.get(v.id)) for v in Release.objects.filter(project=project)])

    def post(self, request, slug, project_id):
        member = self.project_member(slug, project_id)
        roles.require(request.user, project_id, "manage_versions", "Your role does not allow this.")
        project = member.project
        version = Release(project=project, name=_name(request.data))
        _apply_version(version, request.data)
        try:
            with transaction.atomic():
                version.save()
        except IntegrityError:
            raise ValidationError({"name": "A release with this name already exists."})
        return Response(version_payload(version), status=status.HTTP_201_CREATED)


def _date(data, key):
    from django.utils.dateparse import parse_date

    raw = data.get(key)
    if raw in (None, ""):
        return None
    value = parse_date(str(raw)[:10])
    if value is None:
        raise ValidationError({key: "Use YYYY-MM-DD."})
    return value


def _apply_version(version, data):
    if "name" in data:
        version.name = _name(data)
    if "description" in data:
        version.description = str(data.get("description") or "")[:5000]
    for key in ("start_date", "release_date"):
        if key in data:
            setattr(version, key, _date(data, key))
    if version.start_date and version.release_date and version.start_date > version.release_date:
        raise ValidationError({"release_date": "The release date is before the start date."})
    if "status" in data:
        value = data.get("status")
        if value not in dict(Release.STATUSES):
            raise ValidationError({"status": "unreleased, released or archived."})
        if value == Release.RELEASED and version.status != Release.RELEASED:
            version.released_at = timezone.now()
            version.release_date = version.release_date or timezone.now().date()
        if value == Release.UNRELEASED:
            version.released_at = None
        version.status = value
    if "release_notes" in data:
        version.release_notes = str(data.get("release_notes") or "")[:50000]
    if "sort_order" in data:
        try:
            version.sort_order = float(data["sort_order"])
        except (TypeError, ValueError):
            raise ValidationError({"sort_order": "Number."})


class VersionDetailView(BaseWorkItemView):
    def _get(self, project, pk):
        version = Release.objects.filter(project=project, pk=pk).first()
        if version is None:
            raise NotFound("Release not found.")
        return version

    def patch(self, request, slug, project_id, pk):
        member = self.project_member(slug, project_id)
        roles.require(request.user, project_id, "manage_versions", "Your role does not allow this.")
        project = member.project
        version = self._get(project, pk)
        _apply_version(version, request.data)
        # Jira asks where unresolved items go when releasing; we move them to another release when given
        move_to = request.data.get("move_open_to")
        with transaction.atomic():
            try:
                with transaction.atomic():
                    version.save()
            except IntegrityError:
                raise ValidationError({"name": "A release with this name already exists."})
            if move_to and version.status == Release.RELEASED:
                target = self._get(project, move_to)
                open_links = IssueRelease.objects.filter(version=version, kind=IssueRelease.FIX).exclude(
                    issue__state__group__in=["completed", "cancelled"]
                )
                for link in open_links:
                    IssueRelease.objects.get_or_create(
                        issue_id=link.issue_id, version=target, kind=IssueRelease.FIX, project=project
                    )
                IssueRelease.all_objects.filter(id__in=open_links.values("id")).delete()
        counts = _version_counts(project)
        return Response(version_payload(version, counts.get(version.id)))

    def delete(self, request, slug, project_id, pk):
        member = self.project_member(slug, project_id)
        roles.require(request.user, project_id, "manage_versions", "Your role does not allow this.")
        project = member.project
        version = self._get(project, pk)
        with transaction.atomic():
            IssueRelease.all_objects.filter(version=version).delete()
            version.delete(soft=False)
        return Response(status=status.HTTP_204_NO_CONTENT)


class VersionNotesView(BaseWorkItemView):
    """Draft release notes built from the done items fixed in a release (`?audience=customer` hides internal work)."""

    def get(self, request, slug, project_id, pk):
        project = self.project_member(slug, project_id).project
        version = Release.objects.filter(project=project, pk=pk).first()
        if version is None:
            raise NotFound("Release not found.")
        audience = "customer" if request.query_params.get("audience") == "customer" else "internal"
        return Response(build_release_notes(version, audience))


class ComponentListView(BaseWorkItemView):
    def get(self, request, slug, project_id):
        project = self.project_member(slug, project_id).project
        return Response([component_payload(c) for c in Component.objects.filter(project=project)])

    def post(self, request, slug, project_id):
        member = self.project_member(slug, project_id)
        roles.require(request.user, project_id, "manage_components", "Your role does not allow this.")
        project = member.project
        component = Component(project=project, name=_name(request.data))
        _apply_component(component, request.data, project)
        try:
            with transaction.atomic():
                component.save()
        except IntegrityError:
            raise ValidationError({"name": "A component with this name already exists."})
        return Response(component_payload(component), status=status.HTTP_201_CREATED)


def _project_user(project, raw, key):
    if raw in (None, ""):
        return None
    try:
        user_id = uuid.UUID(str(raw))
    except ValueError:
        raise ValidationError({key: "Unknown person."})
    if not ProjectMember.objects.filter(project=project, member_id=user_id, is_active=True).exists():
        raise ValidationError({key: "This person is not in the project."})
    return user_id


def _apply_component(component, data, project):
    if "name" in data:
        component.name = _name(data)
    if "description" in data:
        component.description = str(data.get("description") or "")[:5000]
    if "lead_id" in data:
        component.lead_id = _project_user(project, data.get("lead_id"), "lead_id")
    if "default_assignee_id" in data:
        component.default_assignee_id = _project_user(project, data.get("default_assignee_id"), "default_assignee_id")


class ComponentDetailView(BaseWorkItemView):
    def _get(self, project, pk):
        component = Component.objects.filter(project=project, pk=pk).first()
        if component is None:
            raise NotFound("Component not found.")
        return component

    def patch(self, request, slug, project_id, pk):
        member = self.project_member(slug, project_id)
        roles.require(request.user, project_id, "manage_components", "Your role does not allow this.")
        project = member.project
        component = self._get(project, pk)
        _apply_component(component, request.data, project)
        try:
            with transaction.atomic():
                component.save()
        except IntegrityError:
            raise ValidationError({"name": "A component with this name already exists."})
        return Response(component_payload(component))

    def delete(self, request, slug, project_id, pk):
        member = self.project_member(slug, project_id)
        roles.require(request.user, project_id, "manage_components", "Your role does not allow this.")
        project = member.project
        component = self._get(project, pk)
        with transaction.atomic():
            IssueComponent.all_objects.filter(component=component).delete()
            component.delete(soft=False)
        return Response(status=status.HTTP_204_NO_CONTENT)


def _apply_field(field, data):
    if "name" in data:
        field.name = _name(data)
    if "field_type" in data and field._state.adding:
        if data["field_type"] not in dict(CustomField.TYPES):
            raise ValidationError({"field_type": "Unknown field type."})
        field.field_type = data["field_type"]
    if "description" in data:
        field.description = str(data.get("description") or "")[:500]
    if "options" in data:
        options = data.get("options") or []
        if not isinstance(options, list) or len(options) > 200:
            raise ValidationError({"options": "A list of up to 200 options."})
        cleaned = []
        for o in options:
            label = str((o or {}).get("label", "")).strip()[:100] if isinstance(o, dict) else str(o).strip()[:100]
            if not label:
                continue
            oid = str(o.get("id")) if isinstance(o, dict) and o.get("id") else uuid.uuid4().hex[:12]
            color = str(o.get("color", "")) if isinstance(o, dict) else ""
            cleaned.append({"id": oid, "label": label, "color": color[:9]})
        field.options = cleaned
    for key in ("is_active", "visible_to_customers"):
        if key in data:
            setattr(field, key, bool(data[key]))
    if "type_ids" in data:
        field.type_ids = [str(i) for i in (_uuid_list(data.get("type_ids"), "type_ids") or [])]
    if "sort_order" in data:
        try:
            field.sort_order = float(data["sort_order"])
        except (TypeError, ValueError):
            raise ValidationError({"sort_order": "Number."})
    if field.field_type in (CustomField.SELECT, CustomField.MULTI) and not field.options:
        raise ValidationError({"options": "Add at least one option."})


class CustomFieldListView(BaseWorkItemView):
    def get(self, request, slug, project_id):
        project = self.project_member(slug, project_id).project
        return Response([field_payload(f) for f in CustomField.objects.filter(project=project)])

    def post(self, request, slug, project_id):
        project = self.project_member(slug, project_id, ADMIN).project
        if "field_type" not in request.data:
            raise ValidationError({"field_type": "Required."})
        field = CustomField(project=project)
        _apply_field(field, request.data)
        try:
            with transaction.atomic():
                field.save()
        except IntegrityError:
            raise ValidationError({"name": "A field with this name already exists."})
        return Response(field_payload(field), status=status.HTTP_201_CREATED)


class CustomFieldDetailView(BaseWorkItemView):
    def _get(self, project, pk):
        field = CustomField.objects.filter(project=project, pk=pk).first()
        if field is None:
            raise NotFound("Field not found.")
        return field

    def patch(self, request, slug, project_id, pk):
        project = self.project_member(slug, project_id, ADMIN).project
        field = self._get(project, pk)
        _apply_field(field, request.data)
        try:
            with transaction.atomic():
                field.save()
        except IntegrityError:
            raise ValidationError({"name": "A field with this name already exists."})
        return Response(field_payload(field))

    def delete(self, request, slug, project_id, pk):
        project = self.project_member(slug, project_id, ADMIN).project
        field = self._get(project, pk)
        with transaction.atomic():
            CustomFieldValue.all_objects.filter(field=field).delete()
            field.delete(soft=False)
        return Response(status=status.HTTP_204_NO_CONTENT)


def issue_fields_payload(issue):
    extra = IssueExtra.objects.filter(issue=issue).first()
    links = IssueRelease.objects.filter(issue=issue).values_list("version_id", "kind")
    return {
        "issue_id": str(issue.id),
        "type_id": str(issue.type_id) if issue.type_id else None,
        "fix_version_ids": [str(v) for v, k in links if k == IssueRelease.FIX],
        "affects_version_ids": [str(v) for v, k in links if k == IssueRelease.AFFECTS],
        "component_ids": [
            str(c) for c in IssueComponent.objects.filter(issue=issue).values_list("component_id", flat=True)
        ],
        "resolution": extra.resolution if extra else "",
        "resolved_at": extra.resolved_at.isoformat() if extra and extra.resolved_at else None,
        "environment": extra.environment if extra else "",
        "color": extra.color if extra else "",
        "reporter_id": str(extra.reporter_id)
        if extra and extra.reporter_id
        else (str(issue.created_by_id) if issue.created_by_id else None),
        "custom": {
            str(fid): value
            for fid, value in CustomFieldValue.objects.filter(issue=issue).values_list("field_id", "value")
        },
    }


def _activity(issue, actor, field, old, new):
    record_activity(issue, actor, field, old, new)


def _names(model, attr, ids, name_attr="name"):
    return list(model.objects.filter(pk__in=ids).order_by(name_attr).values_list(name_attr, flat=True))


def _display_value(field, value):
    """A custom field value as text for the history line."""
    if value is None or value == "" or value == []:
        return ""
    if field.field_type in (CustomField.SELECT, CustomField.MULTI):
        labels = {str(o.get("id")): o.get("label") for o in field.options or []}
        values = value if isinstance(value, list) else [value]
        return ", ".join(str(labels.get(str(v), v)) for v in values)
    if field.field_type == CustomField.USER:
        from plane.db.models import User

        user = User.objects.filter(pk=value).first()
        return (user.display_name if user else str(value)) or ""
    if field.field_type == CustomField.CHECKBOX:
        return "Yes" if value else "No"
    return str(value)


def _replace_links(model, issue, project, attr, ids, **extra):
    current = set(model.objects.filter(issue=issue, **extra).values_list(attr, flat=True))
    wanted = set(ids)
    model.all_objects.filter(issue=issue, **{f"{attr}__in": current - wanted}, **extra).delete()
    for pk in wanted - current:
        model.objects.create(issue=issue, project=project, **{attr: pk}, **extra)
    return current != wanted


class IssueFieldsView(BaseWorkItemView):
    def get(self, request, slug, project_id, issue_id):
        member = self.project_member(slug, project_id, allow_guest=True)
        project = member.project
        issue = self.get_issue(project, issue_id)
        payload = issue_fields_payload(issue)
        if member.role < MEMBER:
            if not project.guest_view_all_features and issue.created_by_id != request.user.id:
                raise NotFound("Work item not found.")
            visible = {
                str(i) for i in CustomField.objects.filter(project=project, visible_to_customers=True).values_list("id", flat=True)
            }
            payload.update(
                fix_version_ids=[], affects_version_ids=[], component_ids=[], environment="", color="",
                custom={k: v for k, v in payload["custom"].items() if k in visible},
            )
        return Response(payload)

    @transaction.atomic
    def patch(self, request, slug, project_id, issue_id):
        member = self.project_member(slug, project_id)
        project = member.project
        issue = self.get_issue(project, issue_id)
        data = request.data

        if "type_id" in data:
            change_type(issue, data.get("type_id"), request.user)

        for key, kind in (("fix_version_ids", IssueRelease.FIX), ("affects_version_ids", IssueRelease.AFFECTS)):
            ids = _uuid_list(data.get(key), key)
            if ids is None:
                continue
            valid = set(Release.objects.filter(project=project, id__in=ids).values_list("id", flat=True))
            if len(valid) != len(ids):
                raise ValidationError({key: "Unknown release."})
            before = set(IssueRelease.objects.filter(issue=issue, kind=kind).values_list("version_id", flat=True))
            if _replace_links(IssueRelease, issue, project, "version_id", ids, kind=kind):
                record_set_change(
                    issue,
                    request.user,
                    "release" if kind == IssueRelease.FIX else "affects_version",
                    _names(Release, "name", before),
                    _names(Release, "name", ids),
                    label="fix version" if kind == IssueRelease.FIX else "affects version",
                )

        ids = _uuid_list(data.get("component_ids"), "component_ids")
        if ids is not None:
            valid = set(Component.objects.filter(project=project, id__in=ids).values_list("id", flat=True))
            if len(valid) != len(ids):
                raise ValidationError({"component_ids": "Unknown component."})
            before = set(IssueComponent.objects.filter(issue=issue).values_list("component_id", flat=True))
            if _replace_links(IssueComponent, issue, project, "component_id", ids):
                record_set_change(
                    issue,
                    request.user,
                    "component",
                    _names(Component, "name", before),
                    _names(Component, "name", ids),
                    label="component",
                )

        if any(k in data for k in ("resolution", "environment", "reporter_id", "color")):
            extra, _ = IssueExtra.objects.get_or_create(issue=issue, defaults={"project": project})
            if "resolution" in data:
                value = (data.get("resolution") or "").strip()
                if value and value not in RESOLUTIONS:
                    raise ValidationError({"resolution": "Unknown resolution."})
                if value != extra.resolution:
                    _activity(issue, request.user, "resolution", extra.resolution, value)
                extra.resolution = value
                extra.resolved_at = timezone.now() if value else None
            if "environment" in data:
                environment = str(data.get("environment") or "")[:32000]
                if environment != extra.environment:
                    _activity(issue, request.user, "environment", extra.environment, environment)
                extra.environment = environment
            if "reporter_id" in data:
                old_reporter = extra.reporter or issue.created_by
                extra.reporter_id = _project_user(project, data.get("reporter_id"), "reporter_id")
                new_reporter = extra.reporter
                if getattr(old_reporter, "id", None) != getattr(new_reporter, "id", None):
                    _activity(
                        issue,
                        request.user,
                        "reporter",
                        getattr(old_reporter, "display_name", "") or "",
                        getattr(new_reporter, "display_name", "") or "",
                    )
            if "color" in data:
                color = (data.get("color") or "").strip()
                if color and not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
                    raise ValidationError({"color": "Use a colour like #904EE2."})
                extra.color = color
            extra.save()

        custom = data.get("custom")
        if custom is not None:
            if not isinstance(custom, dict):
                raise ValidationError({"custom": "Expected {field_id: value}."})
            fields = {str(f.id): f for f in CustomField.objects.filter(project=project, id__in=list(custom.keys()))}
            for fid, raw in custom.items():
                field = fields.get(str(fid))
                if field is None:
                    raise ValidationError({"custom": f"Unknown field {fid}."})
                try:
                    value = validate_value(field, raw)
                except ValueError as exc:
                    raise ValidationError({"custom": str(exc)})
                if field.field_type == CustomField.USER and value is not None:
                    _project_user(project, value, "custom")
                previous = CustomFieldValue.objects.filter(issue=issue, field=field).first()
                old_text = _display_value(field, previous.value if previous else None)
                new_text = _display_value(field, value)
                if old_text != new_text:
                    record_activity(
                        issue,
                        request.user,
                        "custom_field",
                        old_text,
                        new_text,
                        comment=field.name,
                        new_identifier=field.id,
                    )
                if value is None:
                    CustomFieldValue.all_objects.filter(issue=issue, field=field).delete()
                else:
                    CustomFieldValue.objects.update_or_create(
                        issue=issue, field=field, defaults={"value": value, "project": project}
                    )
        issue.save(update_fields=["updated_at"])
        return Response(issue_fields_payload(issue))


def change_type(issue, raw_type_id, actor):
    """Change the work type, enforcing Epic → Story/Task/Bug → Sub-task."""
    project = issue.project
    allowed = {str(t.id): t for t in wt.project_types(project)}
    new_type = allowed.get(str(raw_type_id)) if raw_type_id else None
    if new_type is None:
        raise ValidationError({"type_id": "Pick one of the project's work types."})
    if issue.type_id == new_type.id:
        return
    parent_type = issue.parent.type if issue.parent_id and issue.parent else None
    child_levels = list(
        Issue.issue_objects.filter(parent=issue).exclude(type__isnull=True).values_list("type__level", flat=True)
    )
    error = wt.hierarchy_error(new_type, parent_type, max(child_levels) if child_levels else None)
    if error:
        raise ValidationError({"type_id": error})
    old = issue.type.name if issue.type_id else ""
    Issue.objects.filter(pk=issue.pk).update(type=new_type, updated_at=timezone.now())
    issue.type = new_type
    record_activity(
        issue, actor, "work_type", old, new_type.name, comment=f"changed work type from {old or 'none'} to {new_type.name}"
    )


class IssueFieldsBulkView(BaseWorkItemView):
    """Releases and components for many items at once, for list chips and filters."""

    def get(self, request, slug, project_id):
        member = self.project_member(slug, project_id, allow_guest=True)
        if member.role < MEMBER:  # versions and components are internal planning
            return Response({"versions": {}, "components": {}, "labels": {}})
        project = member.project
        versions, components, labels = {}, {}, {}
        saved_id = request.GET.get("saved_filter")
        for issue_id, label_id in IssueLabel.objects.filter(project=project).values_list("issue_id", "label_id"):
            labels.setdefault(str(issue_id), []).append(str(label_id))
        for issue_id, version_id, kind in IssueRelease.objects.filter(project=project).values_list(
            "issue_id", "version_id", "kind"
        ):
            versions.setdefault(str(issue_id), {"fix": [], "affects": []})[kind].append(str(version_id))
        for issue_id, component_id in IssueComponent.objects.filter(project=project).values_list(
            "issue_id", "component_id"
        ):
            components.setdefault(str(issue_id), []).append(str(component_id))
        payload = {"versions": versions, "components": components, "labels": labels}
        if saved_id:
            payload["saved_filter_items"] = self._saved_filter_items(project, saved_id)
        return Response(payload)

    @staticmethod
    def _saved_filter_items(project, saved_id):
        """Ids of the project's items a saved JQL filter matches (the board and backlog narrow to these in place)."""
        from plane.utils.filters.filterset import IssueFilterSet

        try:
            uuid.UUID(str(saved_id))
        except ValueError:
            raise ValidationError({"saved_filter": "Not a valid filter id"})
        condition = IssueFilterSet().filter_saved_filter_id_in(None, "saved_filter_id__in", [saved_id])
        matches = Issue.issue_objects.filter(project=project).filter(condition)
        return [str(pk) for pk in matches.values_list("pk", flat=True)]


class WorkspaceTypesView(APIView):
    """Work types across the workspace, for icons on cross-project screens (My work, search)."""

    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request, slug):
        types = IssueType.objects.filter(
            workspace__slug=slug,
            workspace__workspace_member__member=request.user,
            workspace__workspace_member__is_active=True,
        ).distinct()
        return Response([type_payload(t) for t in types])


class EpicListView(BaseWorkItemView):
    """The project's epics with progress roll-ups, for the epic panel, epics page and timeline."""

    def get(self, request, slug, project_id):
        from plane.workitems.rollups import epic_rows

        project = self.project_member(slug, project_id).project
        include_done = request.GET.get("include_done") in ("1", "true")
        return Response({"epics": epic_rows(project, include_done=include_done)})


class EpicLinksView(BaseWorkItemView):
    """{item id: epic id} for every item under an epic, for epic chips on cards and rows."""

    def get(self, request, slug, project_id):
        from plane.workitems.rollups import epic_of

        project = self.project_member(slug, project_id).project
        ids = list(Issue.issue_objects.filter(project=project, parent__isnull=False).values_list("id", flat=True))
        return Response({str(k): str(v) for k, v in epic_of(ids).items()})


class IssueRollupView(BaseWorkItemView):
    """Σ fields for one item: children by status, story points and time over the subtree."""

    def get(self, request, slug, project_id, issue_id):
        from plane.workitems.rollups import rollups

        project = self.project_member(slug, project_id).project
        issue = self.get_issue(project, issue_id)
        return Response(rollups([issue.id])[issue.id])


class EpicChildrenView(BaseWorkItemView):
    """Direct children of one epic, for expanding a row on the epics timeline."""

    def get(self, request, slug, project_id, issue_id):
        from plane.workitems.rollups import epic_children

        project = self.project_member(slug, project_id).project
        epic = self.get_issue(project, issue_id)
        return Response({"children": epic_children(project, epic.id)})


# --- Mentions and smart links -------------------------------------------------------------


KEY_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)-(\d+)$")
MAX_SMART_LINKS = 50
RECENT_WORK_LIMIT = 5


def visible_issues(user, slug):
    """Work items the user may open: active member of the project, guests only on what they raised
    unless the project shows everything to guests."""
    memberships = ProjectMember.objects.filter(
        member=user, is_active=True, workspace__slug=slug, project__archived_at__isnull=True
    )
    guest_only = list(
        memberships.filter(role=5, project__guest_view_all_features=False).values_list("project_id", flat=True)
    )
    queryset = Issue.issue_objects.filter(
        workspace__slug=slug,
        project_id__in=memberships.values("project_id"),
    )
    if guest_only:
        queryset = queryset.exclude(Q(project_id__in=guest_only) & ~Q(created_by=user))
    return queryset


def smart_link_payload(issue):
    return {
        "id": str(issue.id),
        "key": f"{issue.project.identifier}-{issue.sequence_id}",
        "name": issue.name,
        "project_id": str(issue.project_id),
        "type_id": str(issue.type_id) if issue.type_id else None,
        "state": {"name": issue.state.name, "group": issue.state.group, "color": issue.state.color}
        if issue.state
        else None,
        "updated_at": issue.updated_at.isoformat(),
    }


class SmartLinksView(APIView):
    """Live title/type/status for work item keys (CTM-34) mentioned in text, in one request."""

    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request, slug):
        if not WorkspaceMember.objects.filter(workspace__slug=slug, member=request.user, is_active=True).exists():
            raise NotFound("Workspace not found.")
        wanted = {}
        for raw in (request.query_params.get("keys") or "").split(",")[:MAX_SMART_LINKS]:
            match = KEY_RE.match(raw.strip())
            if match:
                wanted[f"{match.group(1).upper()}-{int(match.group(2))}"] = (
                    match.group(1).upper(),
                    int(match.group(2)),
                )
        if not wanted:
            return Response({})
        query = Q()
        for identifier, sequence in wanted.values():
            query |= Q(project__identifier__iexact=identifier, sequence_id=sequence)
        issues = visible_issues(request.user, slug).filter(query).select_related("project", "state")
        return Response({smart_link_payload(i)["key"]: smart_link_payload(i) for i in issues})


class UserRecentWorkView(APIView):
    """The last work items a person was assigned or raised, limited to what the viewer can open."""

    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request, slug, user_id):
        if not WorkspaceMember.objects.filter(workspace__slug=slug, member=request.user, is_active=True).exists():
            raise NotFound("Workspace not found.")
        assigned = IssueAssignee.objects.filter(assignee_id=user_id, deleted_at__isnull=True).values("issue_id")
        queryset = visible_issues(request.user, slug).filter(Q(id__in=assigned) | Q(created_by_id=user_id))
        issues = queryset.select_related("project", "state").order_by("-updated_at")[:RECENT_WORK_LIMIT]
        return Response({"results": [smart_link_payload(i) for i in issues], "total": queryset.count()})
