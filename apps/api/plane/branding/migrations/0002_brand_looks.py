# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

import plane.branding.models

OLD = ("product_name", "logo_url", "favicon_url", "primary_color", "dark_primary_color", "login_tagline")


def copy_into_looks(apps, schema_editor):
    """Each workspace's saved branding becomes its first look, and stays in use."""
    Branding = apps.get_model("branding", "WorkspaceBranding")
    Look = apps.get_model("branding", "BrandLook")
    for b in Branding.objects.all():
        values = {k: getattr(b, k) for k in OLD}
        if any(values.values()):
            Look.objects.create(workspace_id=b.workspace_id, name="Current look", is_active=True, **values)


def copy_back(apps, schema_editor):
    Branding = apps.get_model("branding", "WorkspaceBranding")
    Look = apps.get_model("branding", "BrandLook")
    for look in Look.objects.filter(is_active=True):
        Branding.objects.update_or_create(
            workspace_id=look.workspace_id, defaults={k: getattr(look, k) for k in OLD}
        )


def choice(values):
    return [(v, v) for v in values]


class Migration(migrations.Migration):
    dependencies = [
        ("branding", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="BrandLook",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Created At")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="Last Modified At")),
                ("deleted_at", models.DateTimeField(blank=True, null=True, verbose_name="Deleted At")),
                ("id", models.UUIDField(db_index=True, default=uuid.uuid4, editable=False, primary_key=True, serialize=False, unique=True)),
                ("name", models.CharField(max_length=60)),
                ("is_active", models.BooleanField(default=False)),
                ("product_name", models.CharField(blank=True, default="", max_length=80)),
                ("logo_url", models.CharField(blank=True, default="", max_length=2048)),
                ("favicon_url", models.CharField(blank=True, default="", max_length=2048)),
                ("primary_color", models.CharField(blank=True, default="", max_length=7, validators=[plane.branding.models.validate_hex_color])),
                ("dark_primary_color", models.CharField(blank=True, default="", max_length=7, validators=[plane.branding.models.validate_hex_color])),
                ("login_tagline", models.CharField(blank=True, default="", max_length=200)),
                ("accent_scope", models.CharField(choices=choice(plane.branding.models.ACCENT_SCOPES), default="buttons", max_length=16)),
                ("font_body", models.CharField(choices=choice(plane.branding.models.FONTS), default="inter", max_length=32)),
                ("font_heading", models.CharField(choices=choice(plane.branding.models.FONTS), default="inter", max_length=32)),
                ("radius", models.CharField(choices=choice(plane.branding.models.RADII), default="soft", max_length=16)),
                ("density", models.CharField(choices=choice(plane.branding.models.DENSITIES), default="comfortable", max_length=16)),
                ("sidebar", models.CharField(choices=choice(plane.branding.models.SIDEBARS), default="standard", max_length=16)),
                ("signin_layout", models.CharField(choices=choice(plane.branding.models.SIGNIN_LAYOUTS), default="split", max_length=16)),
                ("signin_background", models.CharField(choices=choice(plane.branding.models.SIGNIN_BACKGROUNDS), default="aurora", max_length=16)),
                ("signin_image_url", models.CharField(blank=True, default="", max_length=2048)),
                ("signin_headline", models.CharField(blank=True, default="", max_length=120)),
                ("created_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="%(class)s_created_by", to=settings.AUTH_USER_MODEL, verbose_name="Created By")),
                ("updated_by", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="%(class)s_updated_by", to=settings.AUTH_USER_MODEL, verbose_name="Last Modified By")),
                ("workspace", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="brand_looks", to="db.workspace")),
            ],
            options={"db_table": "workspace_brand_looks", "ordering": ("created_at",)},
        ),
        migrations.AddConstraint(
            model_name="brandlook",
            constraint=models.UniqueConstraint(
                condition=models.Q(("deleted_at__isnull", True), ("is_active", True)),
                fields=("workspace",),
                name="brand_look_one_active_per_workspace",
            ),
        ),
        migrations.AddField(
            model_name="workspacebranding", name="show_on_sign_in", field=models.BooleanField(default=False)
        ),
        migrations.RunPython(copy_into_looks, copy_back),
    ] + [migrations.RemoveField(model_name="workspacebranding", name=f) for f in OLD]
