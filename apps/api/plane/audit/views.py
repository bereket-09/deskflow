# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import json

from django.http import HttpResponse
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from plane.db.models import User, Workspace, WorkspaceMember

from . import gdpr
from .models import AuditLog, AuditSettings
from .services import get_retention_days, record, to_csv

ADMIN = 20
PAGE_MAX = 200


class WorkspaceAdminMixin:
    permission_classes = [IsAuthenticated]

    def _workspace(self, request, slug):
        ws = Workspace.objects.filter(slug=slug).first()
        if ws is None:
            return None
        ok = WorkspaceMember.objects.filter(workspace=ws, member=request.user, role=ADMIN, is_active=True).exists()
        return ws if ok else None


def _filtered(ws, params):
    # sign-in events have no workspace: show those of people who belong to this one
    member_ids = WorkspaceMember.objects.filter(workspace=ws, is_active=True).values_list("member_id", flat=True)
    from django.db.models import Q

    qs = AuditLog.objects.filter(Q(workspace=ws) | Q(workspace__isnull=True, actor_id__in=list(member_ids)))
    if params.get("actor"):
        qs = qs.filter(actor_id=params["actor"])
    if params.get("action"):
        qs = qs.filter(action__in=[a for a in params["action"].split(",") if a])
    if params.get("q"):
        q = params["q"]
        qs = qs.filter(Q(actor_email__icontains=q) | Q(target_label__icontains=q) | Q(target_id__icontains=q)
                       | Q(ip_address__icontains=q))
    for key, lookup in (("from", "created_at__gte"), ("to", "created_at__lte")):
        if params.get(key):
            dt = parse_datetime(params[key])
            if dt:
                qs = qs.filter(**{lookup: dt})
    return qs.order_by("-created_at")


def _row(r):
    return {
        "id": str(r.id), "created_at": r.created_at.isoformat(), "actor": str(r.actor_id) if r.actor_id else None,
        "actor_email": r.actor_email, "action": r.action, "target_type": r.target_type, "target_id": r.target_id,
        "target_label": r.target_label, "metadata": r.metadata, "ip_address": r.ip_address,
        "user_agent": r.user_agent, "status_code": r.status_code,
    }


class AuditLogListView(WorkspaceAdminMixin, APIView):
    def get(self, request, slug):
        ws = self._workspace(request, slug)
        if ws is None:
            return Response({"error": "Workspace admin access required"}, status=status.HTTP_403_FORBIDDEN)
        qs = _filtered(ws, request.GET)
        try:
            page = max(int(request.GET.get("page", 1)), 1)
            size = min(max(int(request.GET.get("page_size", 50)), 1), PAGE_MAX)
        except ValueError:
            return Response({"error": "page and page_size must be integers"}, status=status.HTTP_400_BAD_REQUEST)
        total = qs.count()
        rows = list(qs[(page - 1) * size : page * size])
        actions = sorted(set(AuditLog.objects.filter(workspace=ws).values_list("action", flat=True).distinct()))
        return Response({"total": total, "page": page, "page_size": size, "results": [_row(r) for r in rows],
                         "actions": actions})


class AuditLogExportView(WorkspaceAdminMixin, APIView):
    def get(self, request, slug):
        ws = self._workspace(request, slug)
        if ws is None:
            return Response({"error": "Workspace admin access required"}, status=status.HTTP_403_FORBIDDEN)
        qs = _filtered(ws, request.GET)[:100_000]
        record(request, "audit.export", workspace=ws, target_type="audit_log", metadata={"filters": dict(request.GET)})
        resp = HttpResponse(to_csv(qs), content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = f'attachment; filename="audit-log-{ws.slug}.csv"'
        return resp


class AuditSettingsView(WorkspaceAdminMixin, APIView):
    def get(self, request, slug):
        ws = self._workspace(request, slug)
        if ws is None:
            return Response({"error": "Workspace admin access required"}, status=status.HTTP_403_FORBIDDEN)
        return Response({"retention_days": get_retention_days(ws)})

    def patch(self, request, slug):
        ws = self._workspace(request, slug)
        if ws is None:
            return Response({"error": "Workspace admin access required"}, status=status.HTTP_403_FORBIDDEN)
        days = request.data.get("retention_days")
        if not isinstance(days, int) or isinstance(days, bool) or days < 0 or days > 3650:
            return Response({"error": "retention_days must be an integer between 0 (keep forever) and 3650"},
                            status=status.HTTP_400_BAD_REQUEST)
        old = get_retention_days(ws)
        AuditSettings.objects.update_or_create(workspace=ws, defaults={"retention_days": days})
        record(request, "audit.retention_change", workspace=ws, target_type="audit_settings",
               metadata={"from": old, "to": days})
        return Response({"retention_days": days})


class _GdprBase(WorkspaceAdminMixin, APIView):
    def _target(self, ws, user_id):
        if not WorkspaceMember.objects.filter(workspace=ws, member_id=user_id).exists():
            return None
        return User.objects.filter(pk=user_id).first()


class GdprExportView(_GdprBase):
    def get(self, request, slug, user_id):
        ws = self._workspace(request, slug)
        if ws is None:
            return Response({"error": "Workspace admin access required"}, status=status.HTTP_403_FORBIDDEN)
        target = self._target(ws, user_id)
        if target is None:
            return Response({"error": "User is not a member of this workspace"}, status=status.HTTP_404_NOT_FOUND)
        record(request, "gdpr.export", workspace=ws, target_type="user", target_id=target.pk, target_label=target.email)
        resp = HttpResponse(json.dumps(gdpr.export_user_data(target), indent=2), content_type="application/json")
        resp["Content-Disposition"] = f'attachment; filename="user-data-{target.pk}.json"'
        return resp


class GdprAnonymiseView(_GdprBase):
    def post(self, request, slug, user_id):
        ws = self._workspace(request, slug)
        if ws is None:
            return Response({"error": "Workspace admin access required"}, status=status.HTTP_403_FORBIDDEN)
        target = self._target(ws, user_id)
        if target is None:
            return Response({"error": "User is not a member of this workspace"}, status=status.HTTP_404_NOT_FOUND)
        if target.pk == request.user.pk:
            return Response({"error": "You cannot anonymise yourself"}, status=status.HTTP_400_BAD_REQUEST)
        if request.data.get("confirm_email", "").strip().lower() != (target.email or "").lower():
            return Response({"error": "Type the user's email address in confirm_email to confirm"},
                            status=status.HTTP_400_BAD_REQUEST)
        # The user row is global. Refuse when they also belong to other workspaces unless the caller is an instance admin.
        others = gdpr.user_workspace_ids(target) - {ws.pk}
        if others and not request.user.is_superuser:
            from plane.license.models import InstanceAdmin

            if not InstanceAdmin.objects.filter(user=request.user).exists():
                return Response(
                    {"error": "This user belongs to other workspaces; only an instance admin can anonymise them"},
                    status=status.HTTP_403_FORBIDDEN,
                )
        old_email = target.email
        gdpr.anonymise_user(target)
        record(request, "gdpr.anonymise", workspace=ws, target_type="user", target_id=target.pk,
               target_label="(anonymised)", metadata={"previous_email_hash": _hash(old_email)})
        # scrub the email from earlier audit rows too
        AuditLog.objects.filter(actor_id=target.pk).update(actor_email="")
        return Response({"status": "anonymised", "user_id": str(target.pk)})


def _hash(value):
    import hashlib

    return hashlib.sha256((value or "").encode()).hexdigest()[:16]
