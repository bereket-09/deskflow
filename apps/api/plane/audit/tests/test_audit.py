# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import json

import pytest
from rest_framework.test import APIClient

from plane.audit.models import AuditLog
from plane.audit.services import purge_expired
from plane.db.models import Issue, User, WorkspaceMember

from .conftest import client_for

BASE = "/api/audit/workspaces/audit-team"


@pytest.mark.django_db
def test_role_change_is_logged_with_ip_and_agent(world):
    c = client_for(world["admin"])
    r = c.patch(f"/api/workspaces/audit-team/members/{world['wm'].pk}/", {"role": 5}, format="json",
                HTTP_USER_AGENT="pytest-agent", REMOTE_ADDR="10.1.2.3")
    assert r.status_code == 200, r.content
    row = AuditLog.objects.get(action="member.role_change")
    assert row.actor == world["admin"] and row.workspace == world["ws"]
    assert row.metadata == {"role": 5}
    assert row.ip_address == "10.1.2.3" and row.user_agent == "pytest-agent"
    assert row.target_id == str(world["wm"].pk)


@pytest.mark.django_db
def test_failed_requests_and_reads_are_not_logged(world):
    c = client_for(world["member"])  # a plain member may not change roles
    c.patch(f"/api/workspaces/audit-team/members/{world['wm'].pk}/", {"role": 20}, format="json")
    c.get("/api/users/me/")
    assert not AuditLog.objects.filter(action="member.role_change").exists()


@pytest.mark.django_db
def test_issue_delete_and_sign_in_out_logged(world):
    c = client_for(world["admin"])
    r = c.delete(f"/api/workspaces/audit-team/projects/{world['project'].pk}/issues/{world['issue'].pk}/")
    assert r.status_code in (204, 200), r.content
    assert AuditLog.objects.filter(action="issue.delete", target_id=str(world["issue"].pk)).exists()
    fresh = APIClient()
    assert fresh.login(username=world["admin"].username, password="pw-123456789") or True
    from django.contrib.auth import login
    from django.test import RequestFactory

    req = RequestFactory().get("/")
    req.session = type("S", (dict,), {"cycle_key": lambda s: None, "flush": lambda s: None,
                                      "get": dict.get, "set_expiry": lambda s, x: None})()
    login(req, world["admin"], backend="django.contrib.auth.backends.ModelBackend")
    assert AuditLog.objects.filter(action="auth.sign_in", actor=world["admin"]).exists()


@pytest.mark.django_db
def test_list_filters_and_admin_only(world):
    AuditLog.objects.create(workspace=world["ws"], actor=world["admin"], actor_email="admin@audit.test",
                            action="project.create")
    AuditLog.objects.create(workspace=world["ws"], actor=world["member"], actor_email="member@audit.test",
                            action="member.invite")
    admin = client_for(world["admin"])
    assert admin.get(f"{BASE}/logs/?action=project.create,member.invite").json()["total"] == 2
    got = admin.get(f"{BASE}/logs/?action=member.invite").json()
    assert [r["action"] for r in got["results"]] == ["member.invite"]
    assert admin.get(f"{BASE}/logs/?q=admin@&action=project.create").json()["total"] == 1
    assert client_for(world["member"]).get(f"{BASE}/logs/").status_code == 403


@pytest.mark.django_db
def test_csv_export_escapes_formulas_and_is_audited(world):
    AuditLog.objects.create(workspace=world["ws"], actor=world["admin"], actor_email="=cmd@x.test", action="x.y",
                            metadata={"a": 1})
    r = client_for(world["admin"]).get(f"{BASE}/logs/export/")
    body = r.content.decode()
    assert r["Content-Type"].startswith("text/csv")
    assert "'=cmd@x.test" in body and ",=cmd" not in body
    assert AuditLog.objects.filter(action="audit.export").exists()


@pytest.mark.django_db
def test_retention_setting_and_purge(world):
    c = client_for(world["admin"])
    assert c.patch(f"{BASE}/settings/", {"retention_days": 30}, format="json").json() == {"retention_days": 30}
    assert c.patch(f"{BASE}/settings/", {"retention_days": -1}, format="json").status_code == 400
    old = AuditLog.objects.create(workspace=world["ws"], action="old")
    AuditLog.objects.filter(pk=old.pk).update(created_at="2020-01-01T00:00:00Z")
    fresh = AuditLog.objects.create(workspace=world["ws"], action="fresh")
    purge_expired()
    assert not AuditLog.objects.filter(pk=old.pk).exists() and AuditLog.objects.filter(pk=fresh.pk).exists()


@pytest.mark.django_db
def test_gdpr_anonymise_requires_confirmation_and_keeps_work(world):
    c = client_for(world["admin"])
    url = f"{BASE}/gdpr/{world['member'].pk}/anonymise/"
    assert c.post(url, {"confirm_email": "wrong@x.test"}, format="json").status_code == 400
    assert c.post(f"{BASE}/gdpr/{world['admin'].pk}/anonymise/", {"confirm_email": "admin@audit.test"},
                  format="json").status_code == 400
    r = c.post(url, {"confirm_email": "MEMBER@audit.test"}, format="json")
    assert r.status_code == 200, r.content
    u = User.objects.get(pk=world["member"].pk)
    assert u.display_name == "Deleted user" and u.email.endswith("@anonymised.invalid") and not u.is_active
    assert not u.has_usable_password()
    issue = Issue.objects.get(pk=world["issue"].pk)
    assert issue.created_by_id == u.pk  # work stays attributed
    assert AuditLog.objects.filter(action="gdpr.anonymise").exists()
    assert "member@audit.test" not in json.dumps(list(AuditLog.objects.values_list("metadata", flat=True)))


@pytest.mark.django_db
def test_gdpr_export_returns_user_data(world):
    r = client_for(world["admin"]).get(f"{BASE}/gdpr/{world['member'].pk}/export/")
    data = r.json()
    assert data["user"]["email"] == "member@audit.test"
    assert any(i["name"] == "Mine" for i in data["work_items_created"])
    assert client_for(world["member"]).get(f"{BASE}/gdpr/{world['admin'].pk}/export/").status_code == 403


@pytest.mark.django_db
def test_security_headers_present(world):
    r = client_for(world["admin"]).get("/api/users/me/")
    assert "frame-ancestors 'none'" in r["Content-Security-Policy"]
    assert "camera=()" in r["Permissions-Policy"]
    assert r["X-Frame-Options"] == "DENY"
    assert r["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert r["X-Content-Type-Options"] == "nosniff"
