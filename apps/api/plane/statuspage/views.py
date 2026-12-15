# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Admin settings and the anonymous read-only status feed."""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from plane.authentication.session import BaseSessionAuthentication
from plane.db.models import Workspace, WorkspaceMember
from plane.statuspage.models import PublicIncident, StatusComponent, StatusPageSettings, StatusSubscriber
from plane.support.models import MajorIncident

HISTORY_DAYS = 90
RANK = {"operational": 0, PublicIncident.DEGRADED: 1, PublicIncident.OUTAGE: 2}


class StatusFeedThrottle(AnonRateThrottle):
    scope = "anon"


class SubscribeThrottle(AnonRateThrottle):
    """Per client address; the per-address cooldown in the view limits mails to one address."""

    scope = "status_subscribe"

    def get_rate(self):
        return "10/hour"


def _iso(value):
    return value.isoformat() if value else None


def resolved_time(inc):
    """When it was resolved; incidents resolved before resolved_at existed fall back to their last change."""
    return (inc.resolved_at or inc.updated_at) if inc.is_resolved else None


def public_incident_payload(entry, resolved_at=None):
    inc = entry.incident
    return {
        "id": str(entry.id),  # the status entry id, never the internal incident id
        "title": inc.title,
        "impact": entry.impact,
        "is_resolved": inc.is_resolved,
        "started_at": _iso(inc.created_at),
        "resolved_at": _iso(resolved_time(inc)),
        "components": [c.name for c in entry.components.all()],
        "updates": [{"body": u.body, "created_at": _iso(u.created_at)} for u in inc.updates.all()],
    }


class StatusPageFeedView(APIView):
    """Public (no sign-in). Returns 404, the same as for an unknown workspace, unless an admin turned the page on."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [StatusFeedThrottle]

    def get(self, request, slug):
        cfg = (
            StatusPageSettings.objects.filter(workspace__slug=slug, is_enabled=True).select_related("workspace").first()
        )
        if cfg is None:
            raise NotFound()
        since = timezone.now() - timedelta(days=HISTORY_DAYS)
        entries = list(
            PublicIncident.objects.filter(workspace=cfg.workspace, is_public=True)
            .filter(incident__deleted_at__isnull=True)
            .select_related("incident")
            .prefetch_related("incident__updates", "components")
            .order_by("-incident__created_at")
        )
        current = [e for e in entries if not e.incident.is_resolved]
        history = [e for e in entries if e.incident.is_resolved and resolved_time(e.incident) >= since]
        overall = max((e.impact for e in current), key=RANK.get, default="operational")
        today = timezone.now().date()
        worst = {}
        for e in current + history:
            start = e.incident.created_at.date()
            end = resolved_time(e.incident).date() if e.incident.is_resolved else today
            for n in range((end - start).days + 1):
                day = start + timedelta(days=n)
                if (today - day).days < HISTORY_DAYS and RANK[e.impact] > RANK.get(worst.get(day), 0):
                    worst[day] = e.impact
        components = []
        for comp in StatusComponent.objects.filter(workspace=cfg.workspace):
            hits = [e.impact for e in current if comp.id in {c.id for c in e.components.all()}]
            components.append({"id": str(comp.id), "name": comp.name, "status": max(hits, key=RANK.get, default="operational")})
        days = [
            {"date": (today - timedelta(days=n)).isoformat(), "status": worst.get(today - timedelta(days=n), "operational")}
            for n in range(HISTORY_DAYS - 1, -1, -1)
        ]
        response = Response(
            {
                "title": cfg.title or cfg.workspace.name,
                "status": overall,
                "incidents": [public_incident_payload(e) for e in current],
                "history": [public_incident_payload(e) for e in history],
                "days": days,
                "components": components,
            }
        )
        response["Cache-Control"] = "public, max-age=30"
        return response


class AdminBase(APIView):
    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        workspace = Workspace.objects.filter(slug=kwargs.get("slug")).first()
        member = (
            WorkspaceMember.objects.filter(workspace=workspace, member=request.user, is_active=True, role__gte=15).first()
            if workspace
            else None
        )
        if member is None:
            raise NotFound()
        self.workspace, self.member = workspace, member
        if request.method not in ("GET", "HEAD", "OPTIONS") and member.role < 20:
            from rest_framework.exceptions import PermissionDenied

            raise PermissionDenied("Only workspace admins can change the status page.")


def settings_payload(ws, cfg):
    return {"is_enabled": bool(cfg and cfg.is_enabled), "title": cfg.title if cfg else "", "url": f"/status/{ws.slug}"}


class StatusPageSettingsView(AdminBase):
    def get(self, request, slug):
        return Response(settings_payload(self.workspace, StatusPageSettings.objects.filter(workspace=self.workspace).first()))

    def patch(self, request, slug):
        cfg, _ = StatusPageSettings.objects.get_or_create(workspace=self.workspace)
        if "is_enabled" in request.data:
            cfg.is_enabled = bool(request.data["is_enabled"])
        if "title" in request.data:
            cfg.title = str(request.data["title"] or "").strip()[:120]
        cfg.save()
        return Response(settings_payload(self.workspace, cfg))


def admin_incident_payload(inc, entry):
    return {
        "id": str(inc.id),
        "title": inc.title,
        "is_resolved": inc.is_resolved,
        "created_at": _iso(inc.created_at),
        "is_public": bool(entry and entry.is_public),
        "impact": entry.impact if entry else PublicIncident.DEGRADED,
        "components": [str(c.id) for c in entry.components.all()] if entry else [],
    }


class StatusPageIncidentsView(AdminBase):
    def get(self, request, slug):
        incidents = list(MajorIncident.objects.filter(workspace=self.workspace)[:100])
        entries = {
            e.incident_id: e for e in PublicIncident.objects.filter(incident__in=incidents).prefetch_related("components")
        }
        return Response([admin_incident_payload(i, entries.get(i.id)) for i in incidents])

    @transaction.atomic
    def patch(self, request, slug, pk):
        inc = MajorIncident.objects.filter(workspace=self.workspace, pk=pk).first()
        if inc is None:
            raise NotFound()
        entry, _ = PublicIncident.objects.get_or_create(incident=inc, defaults={"workspace": self.workspace})
        newly_public = False
        if "is_public" in request.data:
            newly_public = bool(request.data["is_public"]) and not entry.is_public and entry.announced_at is None
            entry.is_public = bool(request.data["is_public"])
        if request.data.get("impact") in dict(PublicIncident.IMPACTS):
            entry.impact = request.data["impact"]
        entry.save()
        if "components" in request.data:
            ids = request.data["components"] if isinstance(request.data["components"], list) else []
            entry.components.set(StatusComponent.objects.filter(workspace=self.workspace, pk__in=ids))
        if newly_public and not inc.is_resolved:
            from plane.statuspage.notify import queue

            queue(inc.id, "new")
        return Response(admin_incident_payload(inc, entry))


def component_payload(c):
    return {"id": str(c.id), "name": c.name, "position": c.position}


class StatusComponentsView(AdminBase):
    def get(self, request, slug):
        return Response([component_payload(c) for c in StatusComponent.objects.filter(workspace=self.workspace)])

    def post(self, request, slug):
        name = str(request.data.get("name", "")).strip()[:80]
        if not name:
            return Response({"name": ["Required"]}, status=status.HTTP_400_BAD_REQUEST)
        last = StatusComponent.objects.filter(workspace=self.workspace).count()
        c = StatusComponent.objects.create(workspace=self.workspace, name=name, position=last)
        return Response(component_payload(c), status=status.HTTP_201_CREATED)

    def patch(self, request, slug, pk):
        c = StatusComponent.objects.filter(workspace=self.workspace, pk=pk).first()
        if c is None:
            raise NotFound()
        name = str(request.data.get("name", c.name)).strip()[:80]
        if name:
            c.name = name
        if isinstance(request.data.get("position"), int):
            c.position = request.data["position"]
        c.save()
        return Response(component_payload(c))

    def delete(self, request, slug, pk):
        c = StatusComponent.objects.filter(workspace=self.workspace, pk=pk).first()
        if c is None:
            raise NotFound()
        c.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def subscriber_payload(sub):
    state = "unsubscribed" if sub.unsubscribed_at else "active" if sub.confirmed_at else "pending"
    return {
        "id": str(sub.id),
        "email": sub.email,
        "state": state,
        "components": [str(c.id) for c in sub.components.all()],
        "subscribed_at": _iso(sub.confirmed_at or sub.created_at),
    }


class StatusSubscribersView(AdminBase):
    """Workspace admins see who gets status emails and can remove an address (emails are personal data)."""

    def get(self, request, slug):
        if self.member.role < 20:
            from rest_framework.exceptions import PermissionDenied

            raise PermissionDenied("Only workspace admins can see subscribers.")
        subs = StatusSubscriber.objects.filter(workspace=self.workspace).prefetch_related("components").order_by("email")
        return Response([subscriber_payload(s) for s in subs])

    def delete(self, request, slug, pk):
        sub = StatusSubscriber.objects.filter(workspace=self.workspace, pk=pk).first()
        if sub is None:
            raise NotFound()
        sub.delete(soft=False)
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------- subscriptions (public, no account)

COOLDOWN = timedelta(minutes=10)


def _enabled_workspace(slug):
    cfg = StatusPageSettings.objects.filter(workspace__slug=slug, is_enabled=True).select_related("workspace").first()
    if cfg is None:
        raise NotFound()
    return cfg.workspace


class SubscribeView(APIView):
    """POST {email}. Always answers the same, whether or not the address is already known, and mails a confirm link."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [SubscribeThrottle]

    def post(self, request, slug):
        from django.core.exceptions import ValidationError
        from django.core.validators import validate_email

        from plane.statuspage.notify import send_confirmation

        workspace = _enabled_workspace(slug)
        email = str(request.data.get("email", "")).strip().lower()[:254]
        try:
            validate_email(email)
        except ValidationError:
            return Response({"email": ["Enter a valid email address."]}, status=status.HTTP_400_BAD_REQUEST)
        raw = request.data.get("components") or []
        wanted = (
            list(StatusComponent.objects.filter(workspace=workspace, id__in=[str(c) for c in raw][:50]))
            if isinstance(raw, list)
            else []
        )
        sub, _ = StatusSubscriber.objects.get_or_create(workspace=workspace, email=email)
        now = timezone.now()
        if sub.is_active:
            pass  # already subscribed: no mail, same answer, choices unchanged (anyone could type the address)
        elif sub.confirmation_sent_at and now - sub.confirmation_sent_at < COOLDOWN:
            pass  # one confirmation per address per 10 minutes
        else:
            if sub.unsubscribed_at:
                sub.unsubscribed_at = None
                sub.confirmed_at = None
            sub.confirmation_sent_at = now
            sub.save(update_fields=["confirmation_sent_at", "unsubscribed_at", "confirmed_at", "updated_at"])
            sub.components.set(wanted)
            try:
                send_confirmation(sub)
            except Exception:
                import logging

                logging.getLogger("plane.statuspage").exception("Could not send status confirmation")
        return Response({"detail": "If the address is valid, a confirmation link is on its way."}, status=status.HTTP_202_ACCEPTED)


def _redirect(slug, query):
    from django.conf import settings
    from django.http import HttpResponseRedirect

    base = (getattr(settings, "APP_BASE_URL", "") or getattr(settings, "WEB_URL", "") or "").rstrip("/")
    return HttpResponseRedirect(f"{base}/status/{slug}?{query}")


class ConfirmSubscriptionView(APIView):
    """POST confirms. GET (old links, link scanners) only sends people to the page with the Confirm button."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request, slug, token):
        return _redirect(slug, f"confirm={token}")

    def post(self, request, slug, token):
        sub = StatusSubscriber.objects.filter(workspace__slug=slug, confirm_token=token).first()
        if sub is None:
            raise NotFound()
        if sub.confirmed_at is None or sub.unsubscribed_at is not None:
            sub.confirmed_at, sub.unsubscribed_at = timezone.now(), None
            sub.save(update_fields=["confirmed_at", "unsubscribed_at", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class UnsubscribeView(APIView):
    """POST unsubscribes: the page's button and mail apps' one-click List-Unsubscribe."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def _do(self, slug, token):
        sub = StatusSubscriber.objects.filter(workspace__slug=slug, unsubscribe_token=token).first()
        if sub is None:
            raise NotFound()
        if sub.unsubscribed_at is None:
            sub.unsubscribed_at = timezone.now()
            sub.save(update_fields=["unsubscribed_at", "updated_at"])
        return sub

    def get(self, request, slug, token):
        # no change on GET: the page asks for a click (POST)
        return _redirect(slug, f"unsubscribe={token}")

    def post(self, request, slug, token):
        self._do(slug, token)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PreferencesThrottle(AnonRateThrottle):
    scope = "status_preferences"

    def get_rate(self):
        return "60/hour"


class SubscriberPreferencesView(APIView):
    """GET/PATCH {components: [...]} with the token from the subscriber's own mail: change which components they hear
    about without unsubscribing. Answers only with the address's own choices; empty list = every component."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [PreferencesThrottle]

    def _sub(self, slug, token):
        sub = (
            StatusSubscriber.objects.filter(
                workspace__slug=slug, unsubscribe_token=token, confirmed_at__isnull=False, unsubscribed_at__isnull=True
            )
            .prefetch_related("components")
            .first()
        )
        if sub is None:
            raise NotFound()
        return sub

    def get(self, request, slug, token):
        sub = self._sub(slug, token)
        return Response({"components": [str(c.id) for c in sub.components.all()]})

    def patch(self, request, slug, token):
        sub = self._sub(slug, token)
        raw = request.data.get("components")
        if not isinstance(raw, list):
            return Response({"components": ["A list of component ids."]}, status=status.HTTP_400_BAD_REQUEST)
        sub.components.set(StatusComponent.objects.filter(workspace=sub.workspace, id__in=[str(c) for c in raw][:50]))
        return Response({"components": [str(c.id) for c in sub.components.all()]})

