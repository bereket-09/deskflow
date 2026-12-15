# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""White label per workspace: saved looks (name, logo, colours, fonts, corners, density, sidebar, sign-in page),
one of them active. One workspace may lend its active look to the sign-in page."""

# Python imports
import re

# Django imports
from django.core.exceptions import ValidationError
from django.db import models

# Module imports
from plane.db.models.base import BaseModel

DEFAULT_PRODUCT_NAME = "Deskflow"
DEFAULT_PRIMARY_COLOR = "#E30613"


def validate_hex_color(value):
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", value or ""):
        raise ValidationError("Use a hex colour such as #E30613.")


FONTS = (
    "inter", "system", "manrope", "plus-jakarta-sans", "dm-sans", "ibm-plex-sans", "outfit", "space-grotesk",
    "geist", "source-serif-4", "fraunces",
)
RADII = ("sharp", "soft", "round")
DENSITIES = ("compact", "comfortable", "spacious")
SIDEBARS = ("standard", "tinted", "dark")
SIGNIN_LAYOUTS = ("split", "centered", "minimal")
SIGNIN_BACKGROUNDS = ("aurora", "grid", "solid", "image")
ACCENT_SCOPES = ("buttons", "everywhere")
MAX_LOOKS = 5

# What a look holds, with the value used when it is blank (blank text means "use the default")
LOOK_DEFAULTS = {
    "product_name": "",
    "logo_url": "",
    "favicon_url": "",
    "primary_color": "",
    "dark_primary_color": "",
    "login_tagline": "",
    "accent_scope": "buttons",
    "font_body": "inter",
    "font_heading": "inter",
    "radius": "soft",
    "density": "comfortable",
    "sidebar": "standard",
    "signin_layout": "split",
    "signin_background": "aurora",
    "signin_image_url": "",
    "signin_headline": "",
}


def _choices(values):
    return [(v, v) for v in values]


class BrandLook(BaseModel):
    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="brand_looks")
    name = models.CharField(max_length=60)
    is_active = models.BooleanField(default=False)
    product_name = models.CharField(max_length=80, blank=True, default="")
    logo_url = models.CharField(max_length=2048, blank=True, default="")
    favicon_url = models.CharField(max_length=2048, blank=True, default="")
    primary_color = models.CharField(max_length=7, blank=True, default="", validators=[validate_hex_color])
    dark_primary_color = models.CharField(max_length=7, blank=True, default="", validators=[validate_hex_color])
    login_tagline = models.CharField(max_length=200, blank=True, default="")
    # Where the brand colour goes: primary buttons only (default), or every accent (links, focus, selection)
    accent_scope = models.CharField(max_length=16, choices=_choices(ACCENT_SCOPES), default="buttons")
    font_body = models.CharField(max_length=32, choices=_choices(FONTS), default="inter")
    font_heading = models.CharField(max_length=32, choices=_choices(FONTS), default="inter")
    radius = models.CharField(max_length=16, choices=_choices(RADII), default="soft")
    density = models.CharField(max_length=16, choices=_choices(DENSITIES), default="comfortable")
    sidebar = models.CharField(max_length=16, choices=_choices(SIDEBARS), default="standard")
    signin_layout = models.CharField(max_length=16, choices=_choices(SIGNIN_LAYOUTS), default="split")
    signin_background = models.CharField(max_length=16, choices=_choices(SIGNIN_BACKGROUNDS), default="aurora")
    signin_image_url = models.CharField(max_length=2048, blank=True, default="")
    signin_headline = models.CharField(max_length=120, blank=True, default="")

    class Meta:
        db_table = "workspace_brand_looks"
        ordering = ("created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["workspace"],
                condition=models.Q(is_active=True, deleted_at__isnull=True),
                name="brand_look_one_active_per_workspace",
            )
        ]

    def __str__(self):
        return f"{self.name} ({self.workspace_id})"


class WorkspaceBranding(BaseModel):
    """Workspace-wide branding settings; the look itself lives in BrandLook."""

    workspace = models.OneToOneField("db.Workspace", on_delete=models.CASCADE, related_name="branding")
    # This workspace's active look is the one the sign-in page shows (one workspace at a time)
    show_on_sign_in = models.BooleanField(default=False)

    class Meta:
        db_table = "workspace_branding"

    def __str__(self):
        return f"Branding for {self.workspace_id}"
