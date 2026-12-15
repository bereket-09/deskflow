# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from rest_framework.test import APIClient

from plane.branding.models import BrandLook
from plane.branding.tests.conftest import client_for, public_url, url


@pytest.mark.django_db
class TestBranding:
    def test_defaults_when_unset(self, world):
        res = client_for(world["member"]).get(url("brand"))
        assert res.status_code == 200
        assert res.data["product_name"] == "Deskflow"
        assert res.data["primary_color"] == "#E30613"
        assert res.data["is_default"] is True

    def test_guest_can_read(self, world):
        assert client_for(world["guest"]).get(url("brand")).status_code == 200

    def test_non_member_gets_404(self, world):
        assert client_for(world["outsider"]).get(url("brand")).status_code == 404

    def test_anonymous_cannot_use_member_endpoint(self, world):
        assert APIClient().get(url("brand")).status_code in (401, 403)

    def test_admin_can_update(self, world):
        res = client_for(world["admin"]).patch(
            url("brand"),
            {"product_name": "Acme Hub", "primary_color": "#0a84ff", "logo_url": "https://acme.test/logo.svg"},
            format="json",
        )
        assert res.status_code == 200
        assert res.data["product_name"] == "Acme Hub"
        assert res.data["primary_color"] == "#0A84FF"
        assert res.data["is_default"] is False
        assert BrandLook.objects.get(workspace=world["ws"], is_active=True).logo_url == "https://acme.test/logo.svg"

    def test_member_cannot_update(self, world):
        res = client_for(world["member"]).patch(url("brand"), {"product_name": "X"}, format="json")
        assert res.status_code == 403
        assert not BrandLook.objects.exists()

    def test_admin_of_other_workspace_cannot_update(self, world):
        res = client_for(world["outsider"]).patch(url("brand"), {"product_name": "X"}, format="json")
        assert res.status_code == 404

    @pytest.mark.parametrize("color", ["red", "#FFF", "#GGGGGG", "E30613", "#E306133"])
    def test_rejects_bad_colour(self, world, color):
        res = client_for(world["admin"]).patch(url("brand"), {"primary_color": color}, format="json")
        assert res.status_code == 400

    @pytest.mark.parametrize("link", ["javascript:alert(1)", "data:text/html,x", "//evil.test/x.png", "ftp://a/b"])
    def test_rejects_unsafe_urls(self, world, link):
        for key in ("logo_url", "favicon_url"):
            res = client_for(world["admin"]).patch(url("brand"), {key: link}, format="json")
            assert res.status_code == 400

    def test_rejects_unknown_field_and_long_name(self, world):
        admin = client_for(world["admin"])
        assert admin.patch(url("brand"), {"workspace": "x"}, format="json").status_code == 400
        assert admin.patch(url("brand"), {"product_name": "x" * 81}, format="json").status_code == 400

    def test_reset_to_defaults(self, world):
        admin = client_for(world["admin"])
        admin.patch(url("brand"), {"product_name": "Acme"}, format="json")
        res = admin.delete(url("brand"))
        assert res.status_code == 200
        assert res.data["product_name"] == "Deskflow"
        assert client_for(world["member"]).delete(url("brand")).status_code == 403

    def test_blank_value_falls_back_to_default(self, world):
        admin = client_for(world["admin"])
        admin.patch(url("brand"), {"primary_color": "#112233"}, format="json")
        res = admin.patch(url("brand"), {"primary_color": ""}, format="json")
        assert res.data["primary_color"] == "#E30613"

    def test_branding_is_per_workspace(self, world):
        client_for(world["admin"]).patch(url("brand"), {"product_name": "Acme"}, format="json")
        res = client_for(world["outsider"]).get(url("other"))
        assert res.data["product_name"] == "Deskflow"

    def test_public_endpoint_is_anonymous_and_limited(self, world):
        client_for(world["admin"]).patch(
            url("brand"), {"product_name": "Acme", "login_tagline": "Ship it"}, format="json"
        )
        res = APIClient().get(public_url("brand"))
        assert res.status_code == 200
        assert res.data["product_name"] == "Acme"
        assert res.data["login_tagline"] == "Ship it"
        assert set(res.data) == {
            "product_name", "logo_url", "favicon_url", "primary_color", "dark_primary_color", "login_tagline",
        }

    def test_public_unknown_slug_404(self, world):
        assert APIClient().get(public_url("nope")).status_code == 404
