# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Saved looks: several per workspace, one active; the sign-in page uses one chosen workspace's look."""

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from plane.branding.models import BrandLook
from plane.branding.tests.conftest import client_for, url
from plane.license.models import Instance, InstanceAdmin


def looks(slug="brand"):
    return f"/api/branding/workspaces/{slug}/looks/"


SIGN_IN = "/api/branding/public/sign-in/"


@pytest.fixture
def instance_admin(world):
    instance = Instance.objects.create(
        instance_name="t", instance_id="t-1", current_version="1", latest_version="1", last_checked_at=timezone.now()
    )
    InstanceAdmin.objects.create(instance=instance, user=world["admin"], role=20)
    return world["admin"]


@pytest.mark.django_db
class TestLooks:
    def test_two_looks_and_switching_between_them(self, world):
        admin = client_for(world["admin"])
        a = admin.post(looks(), {"name": "Day", "product_name": "Acme", "primary_color": "#0A84FF"}, format="json")
        assert a.status_code == 201 and a.data["is_active"] is True  # the first look is used straight away
        b = admin.post(
            looks(),
            {"name": "Night", "product_name": "Acme Night", "font_body": "manrope", "radius": "round",
             "density": "compact", "sidebar": "dark", "signin_layout": "centered", "signin_background": "grid"},
            format="json",
        )
        assert b.status_code == 201 and b.data["is_active"] is False
        assert client_for(world["member"]).get(url("brand")).data["product_name"] == "Acme"

        r = admin.post(f"{looks()}{b.data['id']}/activate/")
        assert r.status_code == 200
        active = client_for(world["member"]).get(url("brand")).data
        assert active["product_name"] == "Acme Night"
        assert (active["font_body"], active["radius"], active["density"], active["sidebar"]) == (
            "manrope", "round", "compact", "dark",
        )
        listed = admin.get(looks()).data
        assert [(x["name"], x["is_active"]) for x in listed] == [("Day", False), ("Night", True)]

    def test_copy_a_look(self, world):
        admin = client_for(world["admin"])
        a = admin.post(looks(), {"name": "Day", "font_heading": "space-grotesk"}, format="json").data
        c = admin.post(looks(), {"name": "Day copy", "copy_from": a["id"]}, format="json")
        assert c.status_code == 201 and c.data["font_heading"] == "space-grotesk"

    def test_at_most_five_looks(self, world):
        admin = client_for(world["admin"])
        for n in range(5):
            assert admin.post(looks(), {"name": f"L{n}"}, format="json").status_code == 201
        assert admin.post(looks(), {"name": "L6"}, format="json").status_code == 400

    @pytest.mark.parametrize(
        "field,value",
        [("font_body", "comic-sans"), ("radius", "huge"), ("density", "x"), ("sidebar", "neon"),
         ("signin_layout", "x"), ("signin_background", "x"), ("accent_scope", "x"), ("name", ""),
         ("signin_image_url", "javascript:alert(1)"), ("signin_headline", "x" * 121)],
    )
    def test_rejects_bad_values(self, world, field, value):
        res = client_for(world["admin"]).post(looks(), {"name": "L", field: value}, format="json")
        assert res.status_code == 400

    def test_only_admins_change_looks(self, world):
        admin = client_for(world["admin"])
        look = admin.post(looks(), {"name": "Day"}, format="json").data
        member = client_for(world["member"])
        assert member.post(looks(), {"name": "x"}, format="json").status_code == 403
        assert member.patch(f"{looks()}{look['id']}/", {"name": "x"}, format="json").status_code == 403
        assert member.post(f"{looks()}{look['id']}/activate/").status_code == 403
        assert member.delete(f"{looks()}{look['id']}/").status_code == 403
        assert client_for(world["outsider"]).get(looks()).status_code == 404

    def test_old_endpoint_edits_the_active_look(self, world):
        admin = client_for(world["admin"])
        admin.patch(url("brand"), {"product_name": "Acme", "density": "spacious"}, format="json")
        look = BrandLook.objects.get(workspace=world["ws"])
        assert look.is_active and look.product_name == "Acme" and look.density == "spacious"
        res = admin.delete(url("brand"))  # back to the defaults; saved looks are kept
        assert res.data["product_name"] == "Deskflow"
        assert BrandLook.objects.filter(workspace=world["ws"], is_active=False).count() == 1

    def test_deleting_the_active_look_falls_back_to_defaults(self, world):
        admin = client_for(world["admin"])
        look = admin.post(looks(), {"name": "Day", "product_name": "Acme"}, format="json").data
        assert admin.delete(f"{looks()}{look['id']}/").status_code == 204
        assert admin.get(url("brand")).data["product_name"] == "Deskflow"

    def test_looks_stay_in_their_workspace(self, world):
        look = client_for(world["admin"]).post(looks(), {"name": "Day"}, format="json").data
        other_admin = client_for(world["outsider"])
        assert other_admin.patch(f"{looks('other')}{look['id']}/", {"name": "x"}, format="json").status_code == 404
        assert other_admin.post(f"{looks('other')}{look['id']}/activate/").status_code == 404


@pytest.mark.django_db
class TestSignInLook:
    def test_defaults_until_a_workspace_is_chosen(self, world):
        res = APIClient().get(SIGN_IN)
        assert res.status_code == 200
        assert res.data["product_name"] == "Deskflow" and res.data["signin_layout"] == "split"

    def test_instance_admin_picks_the_workspace_whose_look_signs_people_in(self, world, instance_admin):
        admin = client_for(world["admin"])
        admin.post(
            looks(), {"name": "Day", "product_name": "Acme", "signin_headline": "Welcome back"}, format="json"
        )
        assert admin.post("/api/branding/workspaces/brand/sign-in/", {"enabled": True}, format="json").status_code == 200
        res = APIClient().get(SIGN_IN)
        assert res.data["product_name"] == "Acme" and res.data["signin_headline"] == "Welcome back"
        # only what the sign-in page needs; nothing about the workspace itself
        assert "workspace" not in res.data and "id" not in res.data and "name" not in res.data

    def test_workspace_admin_who_is_not_instance_admin_cannot(self, world):
        res = client_for(world["outsider"]).post("/api/branding/workspaces/other/sign-in/", {"enabled": True}, format="json")
        assert res.status_code == 403
