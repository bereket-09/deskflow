# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Branding API.

Members read the active look; workspace admins keep up to five saved looks and switch between them.
The sign-in page reads the active look of the one workspace an instance admin picked (a safe subset only).
"""

# Python imports
import re

# Django imports
from django.db import transaction

# Third party imports
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

# Module imports
from plane.authentication.session import BaseSessionAuthentication
from plane.branding import models as m
from plane.branding.models import DEFAULT_PRIMARY_COLOR, DEFAULT_PRODUCT_NAME, BrandLook, WorkspaceBranding
from plane.db.models import Workspace, WorkspaceMember
from plane.license.models import Instance, InstanceAdmin

ADMIN = 20
HEX = re.compile(r"#[0-9A-Fa-f]{6}")
LOOK_FIELDS = tuple(m.LOOK_DEFAULTS)
LIMITS = {
    "name": 60,
    "product_name": 80,
    "logo_url": 2048,
    "favicon_url": 2048,
    "login_tagline": 200,
    "signin_image_url": 2048,
    "signin_headline": 120,
}
CHOICES = {
    "accent_scope": m.ACCENT_SCOPES,
    "font_body": m.FONTS,
    "font_heading": m.FONTS,
    "radius": m.RADII,
    "density": m.DENSITIES,
    "sidebar": m.SIDEBARS,
    "signin_layout": m.SIGNIN_LAYOUTS,
    "signin_background": m.SIGNIN_BACKGROUNDS,
}
URLS = ("logo_url", "favicon_url", "signin_image_url")
COLORS = ("primary_color", "dark_primary_color")
# What the sign-in page may see; nothing that names or identifies the workspace
PUBLIC_FIELDS = (
    "product_name",
    "logo_url",
    "favicon_url",
    "primary_color",
    "dark_primary_color",
    "login_tagline",
    "font_body",
    "font_heading",
    "radius",
    "signin_layout",
    "signin_background",
    "signin_image_url",
    "signin_headline",
)
# The original public endpoint's fields (kept as they were)
LEGACY_PUBLIC_FIELDS = (
    "product_name",
    "logo_url",
    "favicon_url",
    "primary_color",
    "dark_primary_color",
    "login_tagline",
)


def _look_values(look):
    """The look's values with defaults filled in for anything blank."""
    out = {}
    for key, default in m.LOOK_DEFAULTS.items():
        value = getattr(look, key) if look is not None else default
        out[key] = value or default
    out["product_name"] = out["product_name"] or DEFAULT_PRODUCT_NAME
    out["primary_color"] = (out["primary_color"] or DEFAULT_PRIMARY_COLOR).upper()
    out["dark_primary_color"] = out["dark_primary_color"].upper()
    return out


def _payload(look):
    return {
        **_look_values(look),
        "look_id": str(look.id) if look else None,
        "look_name": look.name if look else "",
        "is_default": look is None,
        "default_product_name": DEFAULT_PRODUCT_NAME,
        "default_primary_color": DEFAULT_PRIMARY_COLOR,
    }


def _look_payload(look):
    return {"id": str(look.id), "name": look.name, "is_active": look.is_active, **_look_values(look)}


def _clean_url(key, value):
    if not value:
        return ""
    # Plain http(s) links or an app-relative path; never javascript:, data: and friends
    if not (re.match(r"https?://[^\s]+$", value, re.I) or re.match(r"/[^\s/][^\s]*$", value)):
        raise ValidationError({key: "Use an https:// link or a path starting with /."})
    return value


def clean_payload(data, allowed=LOOK_FIELDS):
    unknown = [k for k in data if k not in allowed]
    if unknown:
        raise ValidationError({k: "Unknown field." for k in unknown})
    out = {}
    for key, value in data.items():
        if value is None:
            value = ""
        if not isinstance(value, str):
            raise ValidationError({key: "Must be text."})
        value = value.strip()
        if key in LIMITS and len(value) > LIMITS[key]:
            raise ValidationError({key: f"At most {LIMITS[key]} characters."})
        if key in URLS:
            value = _clean_url(key, value)
        elif key in COLORS:
            if value and not HEX.fullmatch(value):
                raise ValidationError({key: "Use a hex colour such as #E30613."})
            value = value.upper()
        elif key in CHOICES:
            if value == "":
                value = m.LOOK_DEFAULTS[key]
            elif value not in CHOICES[key]:
                raise ValidationError({key: f"Pick one of: {', '.join(CHOICES[key])}."})
        elif key == "name" and not value:
            raise ValidationError({key: "Give the look a name."})
        out[key] = value
    return out


def _is_instance_admin(user):
    instance = Instance.objects.first()
    return instance is not None and InstanceAdmin.objects.filter(instance=instance, user=user, role__gte=15).exists()


def active_look(workspace):
    return BrandLook.objects.filter(workspace=workspace, is_active=True).first()


def _activate(look):
    with transaction.atomic():
        BrandLook.objects.filter(workspace_id=look.workspace_id, is_active=True).exclude(pk=look.pk).update(
            is_active=False
        )
        if not look.is_active:
            look.is_active = True
            look.save(update_fields=["is_active", "updated_at"])


class _WorkspaceView(APIView):
    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def member(self, slug):
        workspace = Workspace.objects.filter(slug=slug).first()
        member = (
            WorkspaceMember.objects.filter(workspace=workspace, member=self.request.user, is_active=True).first()
            if workspace
            else None
        )
        if member is None:
            raise NotFound()
        return workspace, member

    def admin(self, slug):
        workspace, member = self.member(slug)
        if member.role != ADMIN:
            raise PermissionDenied("Only workspace admins can change branding.")
        return workspace


class WorkspaceBrandingView(_WorkspaceView):
    """The active look. PATCH edits it (making a first look if there is none); DELETE goes back to the
    defaults and keeps every saved look."""

    def get(self, request, slug):
        workspace, _ = self.member(slug)
        return Response(_payload(active_look(workspace)))

    def patch(self, request, slug):
        workspace = self.admin(slug)
        values = clean_payload(request.data)
        look = active_look(workspace) or BrandLook(workspace=workspace, name="Current look", is_active=True)
        for key, value in values.items():
            setattr(look, key, value)
        look.save()
        return Response(_payload(look))

    def delete(self, request, slug):
        workspace = self.admin(slug)
        BrandLook.objects.filter(workspace=workspace, is_active=True).update(is_active=False)
        return Response(_payload(None))


class LookListView(_WorkspaceView):
    def get(self, request, slug):
        workspace = self.admin(slug)
        return Response([_look_payload(look) for look in BrandLook.objects.filter(workspace=workspace)])

    def post(self, request, slug):
        workspace = self.admin(slug)
        data = dict(request.data)
        copy_from = data.pop("copy_from", None)
        if BrandLook.objects.filter(workspace=workspace).count() >= m.MAX_LOOKS:
            raise ValidationError({"name": f"A workspace keeps at most {m.MAX_LOOKS} looks; delete one first."})
        values = clean_payload(data, allowed=LOOK_FIELDS + ("name",))
        if "name" not in values:
            raise ValidationError({"name": "Give the look a name."})
        look = BrandLook(workspace=workspace)
        if copy_from:
            source = BrandLook.objects.filter(workspace=workspace, pk=copy_from).first()
            if source is None:
                raise ValidationError({"copy_from": "No such look in this workspace."})
            for key in LOOK_FIELDS:
                setattr(look, key, getattr(source, key))
        for key, value in values.items():
            setattr(look, key, value)
        # The first look is used straight away
        look.is_active = not BrandLook.objects.filter(workspace=workspace, is_active=True).exists()
        look.save()
        return Response(_look_payload(look), status=status.HTTP_201_CREATED)


class LookDetailView(_WorkspaceView):
    def look(self, slug, pk):
        workspace = self.admin(slug)
        look = BrandLook.objects.filter(workspace=workspace, pk=pk).first()
        if look is None:
            raise NotFound()
        return look

    def patch(self, request, slug, pk):
        look = self.look(slug, pk)
        for key, value in clean_payload(request.data, allowed=LOOK_FIELDS + ("name",)).items():
            setattr(look, key, value)
        look.save()
        return Response(_look_payload(look))

    def delete(self, request, slug, pk):
        self.look(slug, pk).delete(soft=False)
        return Response(status=status.HTTP_204_NO_CONTENT)


class LookActivateView(LookDetailView):
    def post(self, request, slug, pk):
        look = self.look(slug, pk)
        _activate(look)
        return Response(_look_payload(look))


class SignInLookChoiceView(_WorkspaceView):
    """Use (or stop using) this workspace's active look on the sign-in page. It affects everyone who signs in,
    so it needs an instance admin who also administers this workspace."""

    def post(self, request, slug):
        workspace = self.admin(slug)
        if not _is_instance_admin(request.user):
            raise PermissionDenied("Only an instance admin can choose the sign-in look.")
        enabled = bool(request.data.get("enabled"))
        with transaction.atomic():
            if enabled:
                WorkspaceBranding.objects.exclude(workspace=workspace).update(show_on_sign_in=False)
            WorkspaceBranding.objects.update_or_create(workspace=workspace, defaults={"show_on_sign_in": enabled})
        return Response({"enabled": enabled})

    def get(self, request, slug):
        workspace, _ = self.member(slug)
        flag = WorkspaceBranding.objects.filter(workspace=workspace, show_on_sign_in=True).exists()
        return Response({"enabled": flag, "can_change": _is_instance_admin(request.user)})


class PublicBrandingView(APIView):
    """Unauthenticated read for a workspace's login page: name, logo, favicon, colours and tagline only."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request, slug):
        workspace = Workspace.objects.filter(slug=slug).first()
        if workspace is None:
            raise NotFound()
        full = _look_values(active_look(workspace))
        return Response({k: full[k] for k in LEGACY_PUBLIC_FIELDS})


class PublicSignInLookView(APIView):
    """Unauthenticated: the look of the sign-in page (the chosen workspace's active look, or the defaults)."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        chosen = WorkspaceBranding.objects.filter(show_on_sign_in=True).order_by("-updated_at").first()
        look = active_look(chosen.workspace_id) if chosen else None
        full = _look_values(look)
        return Response({k: full[k] for k in PUBLIC_FIELDS})
