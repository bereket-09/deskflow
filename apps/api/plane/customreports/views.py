# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Custom reports API: save, share, run; plus an ad-hoc run and a check for formulas."""

from django.db.models import Q
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from plane.authentication.session import BaseSessionAuthentication
from plane.customreports import formula as fm
from plane.customreports import services
from plane.customreports.models import ReportSchedule, SavedReport
from plane.db.models import Project, ProjectMember, Workspace, WorkspaceMember

MEMBER, ADMIN = 15, 20
MAX_REPORTS = 200


def payload(r, user):
    return {
        "id": str(r.id),
        "name": r.name,
        "description": r.description,
        "config": r.config,
        "visibility": r.visibility,
        "project": str(r.project_id) if r.project_id else None,
        "owner": {"id": str(r.owner_id), "display_name": r.owner.display_name},
        "is_owner": r.owner_id == user.id,
        "updated_at": r.updated_at.isoformat(),
    }


class Base(APIView):
    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def workspace(self, slug):
        ws = Workspace.objects.filter(slug=slug).first()
        member = WorkspaceMember.objects.filter(workspace=ws, member=self.request.user, is_active=True).first() if ws else None
        if member is None or member.role < MEMBER:
            raise NotFound("Workspace not found.")
        return ws, member

    def project_for(self, ws, project_id):
        if not project_id:
            return None
        pm = ProjectMember.objects.filter(
            project_id=project_id, workspace=ws, member=self.request.user, is_active=True, role__gte=MEMBER,
            project__archived_at__isnull=True,
        ).select_related("project").first()
        if pm is None:
            raise NotFound("Project not found.")
        return pm.project

    def visible_reports(self, ws):
        """Own reports, plus shared ones in the workspace or in a project the user belongs to."""
        mine = ProjectMember.objects.filter(workspace=ws, member=self.request.user, is_active=True).values_list("project_id", flat=True)
        return SavedReport.objects.filter(workspace=ws).filter(
            Q(owner=self.request.user) | Q(visibility=SavedReport.SHARED, project__isnull=True) | Q(visibility=SavedReport.SHARED, project_id__in=mine)
        ).select_related("owner")

    def get_report(self, ws, pk):
        r = self.visible_reports(ws).filter(pk=pk).first()
        if r is None:
            raise NotFound("Report not found.")
        return r


def _apply(report, data, ws, partial):
    if not partial or "name" in data:
        name = str(data.get("name") or "").strip()
        if not name or len(name) > 255:
            raise ValidationError({"name": "A name of up to 255 characters is required."})
        report.name = name
    if "description" in data:
        report.description = str(data.get("description") or "")[:500]
    if "visibility" in data:
        if data["visibility"] not in (SavedReport.PRIVATE, SavedReport.SHARED):
            raise ValidationError({"visibility": "Use private or shared."})
        report.visibility = data["visibility"]
    if not partial or "config" in data:
        report.config = services.clean_config(data.get("config"), report.project)


class ReportListView(Base):
    def get(self, request, slug):
        ws, _ = self.workspace(slug)
        qs = self.visible_reports(ws)
        if request.GET.get("project"):
            qs = qs.filter(project_id=request.GET["project"])
        return Response([payload(r, request.user) for r in qs])

    def post(self, request, slug):
        ws, _ = self.workspace(slug)
        project = self.project_for(ws, request.data.get("project"))
        if SavedReport.objects.filter(workspace=ws, owner=request.user).count() >= MAX_REPORTS:
            raise ValidationError({"detail": f"At most {MAX_REPORTS} reports each."})
        report = SavedReport(workspace=ws, project=project, owner=request.user, created_by=request.user)
        _apply(report, request.data, ws, partial=False)
        report.save()
        return Response(payload(report, request.user), status=status.HTTP_201_CREATED)


class ReportDetailView(Base):
    def get(self, request, slug, pk):
        ws, _ = self.workspace(slug)
        return Response(payload(self.get_report(ws, pk), request.user))

    def _own(self, request, ws, pk):
        report = self.get_report(ws, pk)
        if report.owner_id != request.user.id:
            raise PermissionDenied("Only the owner can change this report.")
        return report

    def patch(self, request, slug, pk):
        ws, _ = self.workspace(slug)
        report = self._own(request, ws, pk)
        _apply(report, request.data, ws, partial=True)
        report.updated_by = request.user
        report.save()
        return Response(payload(report, request.user))

    def delete(self, request, slug, pk):
        ws, _ = self.workspace(slug)
        self._own(request, ws, pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ReportRunSavedView(Base):
    def get(self, request, slug, pk):
        ws, _ = self.workspace(slug)
        report = self.get_report(ws, pk)
        project = self.project_for(ws, report.project_id)
        return Response(services.run_report(report.config, ws, request.user, project))


class ReportRunView(Base):
    """POST {config, project?} runs a report that is not saved (the builder's live preview)."""

    def post(self, request, slug):
        ws, _ = self.workspace(slug)
        project = self.project_for(ws, request.data.get("project"))
        return Response(services.run_report(request.data.get("config"), ws, request.user, project))


class CatalogueView(Base):
    def get(self, request, slug):
        ws, _ = self.workspace(slug)
        project = self.project_for(ws, request.GET.get("project"))
        return Response(services.field_catalogue(ws, project))


class FormulaCheckView(Base):
    def post(self, request, slug):
        self.workspace(slug)
        try:
            fm.validate(str(request.data.get("formula") or ""))
        except fm.FormulaError as exc:
            return Response({"valid": False, "error": str(exc)})
        return Response({"valid": True, "error": None})


def schedule_payload(s):
    return {
        "id": str(s.id),
        "report": str(s.report_id),
        "frequency": s.frequency,
        "weekday": s.weekday,
        "send_hour": s.send_hour,
        "recipients": s.recipients,
        "is_active": s.is_active,
        "last_sent_at": s.last_sent_at.isoformat() if s.last_sent_at else None,
        "last_error": s.last_error,
        "created_by": str(s.created_by_id),
    }


class ScheduleBase(Base):
    def own_schedule(self, ws, member, pk):
        s = ReportSchedule.objects.filter(workspace=ws, pk=pk).select_related("report").first()
        if s is None:
            raise NotFound("Schedule not found.")
        if s.created_by_id != self.request.user.id and member.role < ADMIN:
            raise PermissionDenied("Only the person who set this up can change it.")
        return s

    def apply(self, ws, schedule, data):
        if "frequency" in data:
            if data["frequency"] not in (ReportSchedule.DAILY, ReportSchedule.WEEKLY):
                raise ValidationError({"frequency": "Use daily or weekly."})
            schedule.frequency = data["frequency"]
        for field, low, high in (("weekday", 0, 6), ("send_hour", 0, 23)):
            if field in data:
                try:
                    value = int(data[field])
                except (TypeError, ValueError):
                    raise ValidationError({field: "Must be a number."})
                if not low <= value <= high:
                    raise ValidationError({field: f"Between {low} and {high}."})
                setattr(schedule, field, value)
        if "is_active" in data:
            schedule.is_active = bool(data["is_active"])
        if "recipients" in data:
            ids = data["recipients"]
            if not isinstance(ids, list) or not ids or len(ids) > 50:
                raise ValidationError({"recipients": "Pick between 1 and 50 members."})
            valid = {
                str(i)
                for i in WorkspaceMember.objects.filter(
                    workspace=ws, member_id__in=ids, is_active=True, role__gte=MEMBER
                ).values_list("member_id", flat=True)
            }
            if {str(i) for i in ids} - valid:
                raise ValidationError({"recipients": "Only members of this workspace."})
            schedule.recipients = sorted(valid)


class ReportScheduleListView(ScheduleBase):
    def get(self, request, slug, pk):
        ws, _ = self.workspace(slug)
        report = self.get_report(ws, pk)
        return Response([schedule_payload(s) for s in report.schedules.all()])

    def post(self, request, slug, pk):
        ws, member = self.workspace(slug)
        report = self.get_report(ws, pk)
        if report.owner_id != request.user.id and member.role < ADMIN:
            raise PermissionDenied("Only the owner can schedule a report.")
        schedule = ReportSchedule(report=report, workspace=ws, created_by=request.user, recipients=[str(request.user.id)])
        self.apply(ws, schedule, request.data)
        schedule.save()
        return Response(schedule_payload(schedule), status=status.HTTP_201_CREATED)


class ReportScheduleDetailView(ScheduleBase):
    def patch(self, request, slug, pk):
        ws, member = self.workspace(slug)
        schedule = self.own_schedule(ws, member, pk)
        self.apply(ws, schedule, request.data)
        schedule.save()
        return Response(schedule_payload(schedule))

    def delete(self, request, slug, pk):
        ws, member = self.workspace(slug)
        self.own_schedule(ws, member, pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ReportScheduleSendNowView(ScheduleBase):
    def post(self, request, slug, pk):
        from plane.customreports.schedule import send_schedule

        ws, member = self.workspace(slug)
        schedule = self.own_schedule(ws, member, pk)
        sent = send_schedule(schedule)
        return Response({"sent": sent, "error": schedule.last_error})
