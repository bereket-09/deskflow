# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Slack hook management API. Admins manage hooks, members read them with the webhook URL masked."""

# Python imports
from datetime import time

# Third party imports
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

# Module imports
from plane.authentication.session import BaseSessionAuthentication
from plane.db.models import Project, ProjectMember, Workspace, WorkspaceMember
from plane.slackbridge.messages import build_test_message
from plane.slackbridge.models import (
    EVENTS,
    PRIORITIES,
    DueReminderSetting,
    SlackChannelHook,
    is_valid_webhook_url,
)
from plane.slackbridge.tasks import deliver

ADMIN, MEMBER = 20, 15
MAX_HOOKS_PER_PROJECT = 20


def hook_payload(hook):
    return {
        "id": str(hook.id),
        "project": str(hook.project_id),
        "name": hook.name,
        "webhook_url": hook.masked_url,
        "events": hook.events,
        "priorities": hook.priorities,
        "labels": hook.labels,
        "is_active": hook.is_active,
        "last_status": hook.last_status,
        "last_error": hook.last_error,
        "last_sent_at": hook.last_sent_at.isoformat() if hook.last_sent_at else None,
        "created_at": hook.created_at.isoformat(),
    }


def _string_list(data, key, allowed=None, required=False):
    value = data.get(key)
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValidationError({key: "Expected a list of strings."})
    value = list(dict.fromkeys(v.strip() for v in value if v.strip()))
    if allowed is not None:
        bad = [v for v in value if v not in allowed]
        if bad:
            raise ValidationError({key: f"Unknown values: {', '.join(bad)}."})
    if required and not value:
        raise ValidationError({key: "Choose at least one."})
    return value


def apply_hook_data(hook, data, creating):
    if creating or "name" in data:
        name = str(data.get("name") or "").strip()
        if not name or len(name) > 100:
            raise ValidationError({"name": "A name of 1 to 100 characters is required."})
        hook.name = name
    if creating or "webhook_url" in data:
        url = str(data.get("webhook_url") or "").strip()
        if not is_valid_webhook_url(url):
            raise ValidationError({"webhook_url": "Use a Slack incoming webhook URL (https://hooks.slack.com/services/...)."})
        hook.webhook_url = url
    if creating or "events" in data:
        hook.events = _string_list(data, "events", EVENTS, required=True)
    if "priorities" in data:
        hook.priorities = _string_list(data, "priorities", PRIORITIES)
    if "labels" in data:
        hook.labels = [label[:255] for label in _string_list(data, "labels")]
    if "is_active" in data:
        if not isinstance(data["is_active"], bool):
            raise ValidationError({"is_active": "Expected true or false."})
        hook.is_active = data["is_active"]


class BaseSlackView(APIView):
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
            raise NotFound()
        return workspace, member

    def project_member(self, slug, project_id, admin=False):
        workspace, _ = self.workspace_member(slug)
        project = Project.objects.filter(pk=project_id, workspace=workspace).first()
        member = (
            ProjectMember.objects.filter(
                workspace=workspace, project=project, member=self.request.user, is_active=True, role__gte=MEMBER
            ).first()
            if project
            else None
        )
        if member is None:
            raise NotFound()
        if admin and member.role < ADMIN:
            raise PermissionDenied("Only project admins can manage Slack hooks.")
        return project

    def get_hook(self, project, pk):
        hook = SlackChannelHook.objects.filter(pk=pk, project=project).first()
        if hook is None:
            raise NotFound()
        return hook


class HookListView(BaseSlackView):
    def get(self, request, slug, project_id):
        project = self.project_member(slug, project_id)
        hooks = SlackChannelHook.objects.filter(project=project)
        return Response([hook_payload(h) for h in hooks])

    def post(self, request, slug, project_id):
        project = self.project_member(slug, project_id, admin=True)
        if SlackChannelHook.objects.filter(project=project).count() >= MAX_HOOKS_PER_PROJECT:
            raise ValidationError({"detail": f"A project can have at most {MAX_HOOKS_PER_PROJECT} Slack hooks."})
        hook = SlackChannelHook(project=project)
        apply_hook_data(hook, request.data, creating=True)
        hook.save()
        return Response(hook_payload(hook), status=status.HTTP_201_CREATED)


class HookDetailView(BaseSlackView):
    def get(self, request, slug, project_id, pk):
        project = self.project_member(slug, project_id)
        return Response(hook_payload(self.get_hook(project, pk)))

    def patch(self, request, slug, project_id, pk):
        project = self.project_member(slug, project_id, admin=True)
        hook = self.get_hook(project, pk)
        apply_hook_data(hook, request.data, creating=False)
        hook.save()
        return Response(hook_payload(hook))

    def delete(self, request, slug, project_id, pk):
        project = self.project_member(slug, project_id, admin=True)
        # Hard delete, so the stored webhook secret does not linger in a soft-deleted row
        self.get_hook(project, pk).delete(soft=False)
        return Response(status=status.HTTP_204_NO_CONTENT)


class HookTestView(BaseSlackView):
    def post(self, request, slug, project_id, pk):
        project = self.project_member(slug, project_id, admin=True)
        hook = self.get_hook(project, pk)
        ok, detail = deliver(hook, build_test_message(hook))
        return Response({"ok": ok, "detail": detail}, status=status.HTTP_200_OK if ok else status.HTTP_502_BAD_GATEWAY)


def setting_payload(setting):
    return {
        "days_before": setting.days_before,
        "remind_at": setting.remind_at.strftime("%H:%M"),
        "also_email": setting.also_email,
    }


class ReminderSettingsView(BaseSlackView):
    def get(self, request, slug):
        workspace, _ = self.workspace_member(slug)
        setting = DueReminderSetting.objects.filter(workspace=workspace).first() or DueReminderSetting(
            workspace=workspace
        )
        return Response(setting_payload(setting))

    def patch(self, request, slug):
        workspace, member = self.workspace_member(slug)
        if member.role < ADMIN:
            raise PermissionDenied("Only workspace admins can change reminder settings.")
        setting = DueReminderSetting.objects.filter(workspace=workspace).first() or DueReminderSetting(
            workspace=workspace
        )
        data = request.data
        if "days_before" in data:
            days = data["days_before"]
            if isinstance(days, bool) or not isinstance(days, int) or not 0 <= days <= 30:
                raise ValidationError({"days_before": "Use a whole number from 0 to 30."})
            setting.days_before = days
        if "remind_at" in data:
            try:
                hour, minute = str(data["remind_at"]).split(":")[:2]
                setting.remind_at = time(int(hour), int(minute))
            except (ValueError, TypeError):
                raise ValidationError({"remind_at": "Use a time like 09:00."})
        if "also_email" in data:
            if not isinstance(data["also_email"], bool):
                raise ValidationError({"also_email": "Expected true or false."})
            setting.also_email = data["also_email"]
        setting.save()
        return Response(setting_payload(setting))
