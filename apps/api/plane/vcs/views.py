# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Connection management (workspace admins), the public webhook receivers, and the per-item links API."""

# Python imports
import hashlib
import hmac
import json
from urllib.parse import urlparse

# Django imports
from django.utils import timezone

# Third party imports
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.parsers import JSONParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

# Module imports
from plane.authentication.session import BaseSessionAuthentication
from plane.db.models import Issue, ProjectMember, Workspace, WorkspaceMember
from plane.vcs import services
from plane.vcs.models import (
    BRANCH,
    COMMIT,
    GITHUB,
    GITLAB,
    PROVIDERS,
    PULL_REQUEST,
    VcsConnection,
    VcsLink,
    generate_secret,
)

ADMIN, MEMBER = 20, 15
MAX_CONNECTIONS = 50
MAX_BODY_BYTES = 5 * 1024 * 1024
LINKS_PER_KIND = 50


def connection_payload(request, conn, secret=None):
    path = f"/api/vcs/hooks/{conn.id}/"
    payload = {
        "id": str(conn.id),
        "provider": conn.provider,
        "name": conn.name,
        "base_url": conn.base_url,
        "move_on_merge": conn.move_on_merge,
        "is_active": conn.is_active,
        "webhook_path": path,
        "webhook_url": request.build_absolute_uri(path),
        "last_delivery_at": conn.last_delivery_at.isoformat() if conn.last_delivery_at else None,
        "last_status": conn.last_status,
        "last_event": conn.last_event,
        "last_error": conn.last_error,
        "created_at": conn.created_at.isoformat(),
    }
    if secret is not None:  # shown once, on creation and rotation
        payload["secret"] = secret
    return payload


def _valid_base_url(value):
    if not value:
        return True
    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.hostname)


class ConnectionView(APIView):
    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def admin_workspace(self, slug):
        workspace = Workspace.objects.filter(slug=slug).first()
        member = (
            WorkspaceMember.objects.filter(workspace=workspace, member=self.request.user, is_active=True).first()
            if workspace
            else None
        )
        if member is None:
            raise NotFound()
        if member.role < ADMIN:
            raise PermissionDenied("Only workspace admins can manage GitHub / GitLab connections.")
        return workspace

    def apply(self, conn, data, creating):
        if creating or "name" in data:
            name = str(data.get("name") or "").strip()
            if not name or len(name) > 100:
                raise ValidationError({"name": "A name of 1 to 100 characters is required."})
            conn.name = name
        if creating:
            if data.get("provider") not in PROVIDERS:
                raise ValidationError({"provider": "Choose github or gitlab."})
            conn.provider = data["provider"]
        if creating or "base_url" in data:
            base = str(data.get("base_url") or "").strip().rstrip("/")
            if len(base) > 300 or not _valid_base_url(base):
                raise ValidationError({"base_url": "Use an http(s) address, or leave it empty."})
            conn.base_url = base
        for flag in ("move_on_merge", "is_active"):
            if flag in data:
                if not isinstance(data[flag], bool):
                    raise ValidationError({flag: "Expected true or false."})
                setattr(conn, flag, data[flag])


class ConnectionListView(ConnectionView):
    def get(self, request, slug):
        workspace = self.admin_workspace(slug)
        conns = VcsConnection.objects.filter(workspace=workspace)
        return Response([connection_payload(request, c) for c in conns])

    def post(self, request, slug):
        workspace = self.admin_workspace(slug)
        if VcsConnection.objects.filter(workspace=workspace).count() >= MAX_CONNECTIONS:
            raise ValidationError({"detail": f"At most {MAX_CONNECTIONS} connections."})
        conn = VcsConnection(workspace=workspace, created_by=request.user)
        self.apply(conn, request.data, creating=True)
        secret = generate_secret()
        conn.secret = secret
        conn.save()
        return Response(connection_payload(request, conn, secret), status=status.HTTP_201_CREATED)


class ConnectionDetailView(ConnectionView):
    def get_connection(self, slug, pk):
        workspace = self.admin_workspace(slug)
        conn = VcsConnection.objects.filter(workspace=workspace, pk=pk).first()
        if conn is None:
            raise NotFound()
        return conn

    def patch(self, request, slug, pk):
        conn = self.get_connection(slug, pk)
        self.apply(conn, request.data, creating=False)
        conn.save()
        return Response(connection_payload(request, conn))

    def delete(self, request, slug, pk):
        conn = self.get_connection(slug, pk)
        VcsLink.objects.filter(connection=conn).delete()
        conn.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ConnectionRotateView(ConnectionDetailView):
    def post(self, request, slug, pk):
        conn = self.get_connection(slug, pk)
        secret = generate_secret()
        conn.secret = secret
        conn.save()
        return Response(connection_payload(request, conn, secret))


# --- Public receivers ---------------------------------------------------------------------------------


class WebhookThrottle(AnonRateThrottle):
    scope = "vcs_webhook"

    def get_rate(self):
        return "600/minute"


def valid_github_signature(secret, body, header):
    if not secret or not isinstance(header, str):
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), header.encode())


def valid_gitlab_token(secret, header):
    if not secret or not isinstance(header, str):
        return False
    return hmac.compare_digest(secret.encode(), header.encode())


class WebhookView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [WebhookThrottle]
    parser_classes = [JSONParser]

    def post(self, request, connection_id):
        conn = VcsConnection.objects.filter(pk=connection_id, is_active=True).first()
        if conn is None:
            raise NotFound()
        try:
            length = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = 0
        if length > MAX_BODY_BYTES:
            return Response({"error": "Payload too large."}, status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
        body = request.body
        if conn.provider == GITHUB:
            ok = valid_github_signature(conn.secret, body, request.headers.get("X-Hub-Signature-256"))
            event = request.headers.get("X-GitHub-Event", "")
        else:
            ok = valid_gitlab_token(conn.secret, request.headers.get("X-Gitlab-Token"))
            event = request.headers.get("X-Gitlab-Event", "")
        if not ok:
            return Response({"error": "Invalid signature."}, status=status.HTTP_401_UNAUTHORIZED)
        try:
            payload = json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            payload = None
        if not isinstance(payload, dict):
            return Response({"error": "Expected a JSON object."}, status=status.HTTP_400_BAD_REQUEST)
        event = event[:50]
        if event not in services.SUPPORTED[conn.provider]:
            self.record(conn, event, "ignored", "")
            return Response({"status": "ignored"})
        try:
            written = services.apply_events(conn, services.HANDLERS[conn.provider](event, payload))
        except Exception:
            self.record(conn, event, "error", "Could not process the delivery.")
            raise
        self.record(conn, event, "ok", "")
        return Response({"status": "ok", "links": written})

    @staticmethod
    def record(conn, event, result, error):
        VcsConnection.objects.filter(pk=conn.pk).update(
            last_delivery_at=timezone.now(), last_status=result, last_event=event, last_error=error
        )


# --- Links on a work item -----------------------------------------------------------------------------


def link_payload(link):
    return {
        "id": str(link.id),
        "kind": link.kind,
        "provider": link.connection.provider,
        "repo": link.repo,
        "ref": link.ref,
        "title": link.title,
        "author": link.author,
        "state": link.state,
        "url": link.url,
        "occurred_at": link.occurred_at.isoformat() if link.occurred_at else None,
    }


class IssueLinksView(APIView):
    """Development info for one item. Staff only: customers (guests) get 404, like an item they cannot open."""

    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request, slug, issue_id):
        issue = Issue.issue_objects.filter(pk=issue_id, workspace__slug=slug).first()
        allowed = issue is not None and ProjectMember.objects.filter(
            project_id=issue.project_id, member=request.user, is_active=True, role__gte=MEMBER
        ).exists()
        if not allowed:
            raise NotFound()
        links = list(
            VcsLink.objects.filter(issue=issue, connection__deleted_at__isnull=True).select_related("connection")
        )
        by_kind = {BRANCH: [], COMMIT: [], PULL_REQUEST: []}
        for link in links:
            if len(by_kind[link.kind]) < LINKS_PER_KIND:
                by_kind[link.kind].append(link_payload(link))
        return Response(
            {
                "branches": by_kind[BRANCH],
                "commits": by_kind[COMMIT],
                "pull_requests": by_kind[PULL_REQUEST],
                "counts": {
                    "branches": sum(1 for l in links if l.kind == BRANCH),
                    "commits": sum(1 for l in links if l.kind == COMMIT),
                    "pull_requests": sum(1 for l in links if l.kind == PULL_REQUEST),
                },
            }
        )
