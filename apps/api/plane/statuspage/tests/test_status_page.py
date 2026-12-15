# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from datetime import timedelta

import pytest
from django.utils import timezone

from plane.db.models import Project, ProjectMember, User, Workspace, WorkspaceMember
from plane.statuspage.models import PublicIncident
from plane.support.models import IncidentUpdate, MajorIncident, SupportDesk
from plane.tests.conftest import django_db_setup  # noqa: F401
from plane.tests.conftest_external import mock_celery, mock_redis  # noqa: F401
from rest_framework.test import APIClient


@pytest.fixture(autouse=True)
def _no_celery(mock_celery):  # noqa: F811
    yield


def user(email):
    u = User.objects.create(email=email, username=email.replace("@", "_").replace(".", "_"))
    u.set_password("pw-123456789")
    u.save()
    return u


def login(u):
    c = APIClient()
    c.force_login(u)
    return c


@pytest.fixture
def w(db):
    admin, member = user("admin@sp.test"), user("member@sp.test")
    ws = Workspace.objects.create(name="Acme", owner=admin, slug="acme")
    WorkspaceMember.objects.create(workspace=ws, member=admin, role=20)
    WorkspaceMember.objects.create(workspace=ws, member=member, role=15)
    project = Project.objects.create(name="Desk", identifier="SECRET", workspace=ws)
    ProjectMember.objects.create(project=project, member=admin, role=20, workspace=ws)
    desk = SupportDesk.objects.create(project=project, workspace=ws)
    pub = MajorIncident.objects.create(desk=desk, workspace=ws, title="API slow")
    priv = MajorIncident.objects.create(desk=desk, workspace=ws, title="Internal DB migration trouble")
    IncidentUpdate.objects.create(incident=pub, body="Investigating", author=admin)
    IncidentUpdate.objects.create(incident=priv, body="Secret detail", author=admin)
    return {"ws": ws, "admin": admin, "member": member, "pub": pub, "priv": priv}


def feed(client=None):
    return (client or APIClient()).get("/api/status-page/public/acme/")


@pytest.mark.django_db
class TestStatusPage:
    def test_disabled_reveals_nothing(self, w):
        r = feed()
        assert r.status_code == 404
        assert r.content == APIClient().get("/api/status-page/public/nope/").content  # same as unknown workspace
        login(w["admin"]).patch(f"/api/status-page/workspaces/acme/incidents/{w['pub'].id}/", {"is_public": True}, format="json")
        assert feed().status_code == 404  # incident public but no settings row yet
        login(w["admin"]).patch("/api/status-page/workspaces/acme/settings/", {"is_enabled": False}, format="json")
        assert feed().status_code == 404  # settings row exists but the page is off

    def test_enabled_shows_only_chosen_incidents(self, w):
        admin = login(w["admin"])
        admin.patch("/api/status-page/workspaces/acme/settings/", {"is_enabled": True}, format="json")
        data = feed().json()
        assert data["status"] == "operational" and data["incidents"] == [] and len(data["days"]) == 90
        admin.patch(f"/api/status-page/workspaces/acme/incidents/{w['priv'].id}/", {"is_public": True, "impact": "outage"}, format="json")
        admin.patch(f"/api/status-page/workspaces/acme/incidents/{w['priv'].id}/", {"is_public": False}, format="json")
        assert feed().json()["incidents"] == []  # a row that was switched back to private stays hidden
        admin.patch(f"/api/status-page/workspaces/acme/incidents/{w['pub'].id}/", {"is_public": True, "impact": "outage"}, format="json")
        data = feed().json()
        assert data["status"] == "outage"
        assert [i["title"] for i in data["incidents"]] == ["API slow"]
        assert data["incidents"][0]["updates"][0]["body"] == "Investigating"
        raw = feed().content.decode()
        for leak in ("Internal DB", "Secret detail", "SECRET", "admin@sp.test", str(w["pub"].id), str(w["priv"].id), "author"):
            assert leak not in raw

    def test_resolved_moves_to_history_and_old_drops_off(self, w):
        admin = login(w["admin"])
        admin.patch("/api/status-page/workspaces/acme/settings/", {"is_enabled": True}, format="json")
        admin.patch(f"/api/status-page/workspaces/acme/incidents/{w['pub'].id}/", {"is_public": True}, format="json")
        assert feed().json()["status"] == "degraded"
        MajorIncident.objects.filter(pk=w["pub"].pk).update(is_resolved=True)
        data = feed().json()
        assert data["status"] == "operational" and [i["title"] for i in data["history"]] == ["API slow"]
        old = timezone.now() - timedelta(days=120)
        MajorIncident.objects.filter(pk=w["pub"].pk).update(created_at=old, updated_at=old)
        assert feed().json()["history"] == []

    def test_admin_endpoints_need_admin(self, w):
        member = login(w["member"])
        assert member.patch("/api/status-page/workspaces/acme/settings/", {"is_enabled": True}, format="json").status_code == 403
        assert APIClient().get("/api/status-page/workspaces/acme/settings/").status_code in (401, 403)
        assert not PublicIncident.objects.filter(is_public=True).exists()
