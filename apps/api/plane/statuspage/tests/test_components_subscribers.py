# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Per-component status, resolved_at on the public page, and email subscriptions."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core import mail
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from plane.statuspage import notify
from plane.statuspage.models import PublicIncident, StatusSubscriber
from plane.support.models import IncidentUpdate, MajorIncident

from .test_status_page import feed, login, w  # noqa: F401

pytestmark = pytest.mark.django_db
BASE = "/api/status-page/workspaces/acme"


@pytest.fixture(autouse=True)
def _outbox(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    cache.clear()
    with patch(
        "plane.license.utils.instance_value.get_email_configuration",
        return_value=("localhost", "", "", "25", "0", "0", "status@acme.test"),
    ):
        yield


@pytest.fixture
def live(w):  # noqa: F811
    admin = login(w["admin"])
    admin.patch(f"{BASE}/settings/", {"is_enabled": True}, format="json")
    return admin


def mk_component(admin, name):
    r = admin.post(f"{BASE}/components/", {"name": name}, format="json")
    assert r.status_code == 201, r.content
    return r.json()["id"]


class TestComponents:
    def test_status_per_component(self, w, live):  # noqa: F811
        api, app = mk_component(live, "API"), mk_component(live, "Mobile app")
        live.patch(f"{BASE}/incidents/{w['pub'].id}/", {"is_public": True, "impact": "outage", "components": [api]}, format="json")
        data = feed().json()
        by = {c["name"]: c["status"] for c in data["components"]}
        assert by == {"API": "outage", "Mobile app": "operational"}
        assert data["incidents"][0]["components"] == ["API"]
        # a private incident on the other component changes nothing
        live.patch(f"{BASE}/incidents/{w['priv'].id}/", {"is_public": False, "components": [app]}, format="json")
        assert {c["name"]: c["status"] for c in feed().json()["components"]}["Mobile app"] == "operational"
        # resolved: back to operational
        MajorIncident.objects.filter(pk=w["pub"].pk).update(is_resolved=True)
        assert {c["name"]: c["status"] for c in feed().json()["components"]}["API"] == "operational"

    def test_components_are_admin_only_and_workspace_scoped(self, w, live):  # noqa: F811
        assert login(w["member"]).post(f"{BASE}/components/", {"name": "X"}, format="json").status_code == 403
        assert APIClient().post(f"{BASE}/components/", {"name": "X"}, format="json").status_code in (401, 403)
        cid = mk_component(live, "API")
        assert live.patch(f"{BASE}/components/{cid}/", {"name": "Public API"}, format="json").json()["name"] == "Public API"
        assert live.delete(f"{BASE}/components/{cid}/").status_code == 204
        assert feed().json()["components"] == []

    def test_resolved_at_comes_from_the_incident(self, w, live):  # noqa: F811
        live.patch(f"{BASE}/incidents/{w['pub'].id}/", {"is_public": True}, format="json")
        resolved = timezone.now() - timedelta(days=3)
        old = timezone.now() - timedelta(days=10)
        MajorIncident.objects.filter(pk=w["pub"].pk).update(is_resolved=True, resolved_at=resolved, updated_at=timezone.now())
        item = feed().json()["history"][0]
        assert item["resolved_at"].startswith(resolved.isoformat()[:16])
        # an incident resolved long ago stays in history by resolved_at even if it was edited recently
        MajorIncident.objects.filter(pk=w["pub"].pk).update(resolved_at=timezone.now() - timedelta(days=200))
        assert feed().json()["history"] == []
        assert old  # silence unused


def subscribe(slug="acme", email="Ann@Example.test", client=None):
    return (client or APIClient()).post(f"/api/status-page/public/{slug}/subscribe/", {"email": email}, format="json")


class TestSubscriptions:
    def test_double_opt_in_then_mail_on_new_update_resolve(self, w, live):  # noqa: F811
        assert subscribe().status_code == 202
        assert len(mail.outbox) == 1
        confirm = mail.outbox[0]
        assert confirm.to == ["ann@example.test"] and "Unsubscribe" not in confirm.body
        sub = StatusSubscriber.objects.get()
        assert not sub.is_active
        # unconfirmed addresses get nothing
        live.patch(f"{BASE}/incidents/{w['pub'].id}/", {"is_public": True}, format="json")
        assert notify.notify_subscribers(w["pub"].id, "new") == 0 and len(mail.outbox) == 1
        r = APIClient().post(f"/api/status-page/public/acme/confirm/{sub.confirm_token}/")
        assert r.status_code == 204
        sub.refresh_from_db()
        assert sub.is_active
        # a new incident is announced once, an update and the resolution follow
        PublicIncident.objects.filter(incident=w["pub"]).update(announced_at=None)
        assert notify.notify_subscribers(w["pub"].id, "new") == 1
        assert notify.notify_subscribers(w["pub"].id, "new") == 0
        upd = IncidentUpdate.objects.filter(incident=w["pub"]).first()
        assert notify.notify_subscribers(w["pub"].id, "update", upd.id) == 1
        assert notify.notify_subscribers(w["pub"].id, "resolved") == 1
        sent = mail.outbox[1:]
        assert len(sent) == 3
        assert "Incident update" in sent[1].subject and "Investigating" in sent[1].body
        for m in sent:
            assert m.to == ["ann@example.test"]
            assert "/status/acme?unsubscribe=" in m.body and "/unsubscribe/" in m.extra_headers["List-Unsubscribe"]
            assert "Internal DB" not in m.body and "SECRET" not in m.body

    def test_unsubscribe_link_stops_mail(self, w, live):  # noqa: F811
        subscribe()
        sub = StatusSubscriber.objects.get()
        APIClient().post(f"/api/status-page/public/acme/confirm/{sub.confirm_token}/")
        live.patch(f"{BASE}/incidents/{w['pub'].id}/", {"is_public": True}, format="json")
        PublicIncident.objects.filter(incident=w["pub"]).update(announced_at=None)
        assert APIClient().post(f"/api/status-page/public/acme/unsubscribe/{sub.unsubscribe_token}/").status_code == 204
        assert notify.notify_subscribers(w["pub"].id, "new") == 0
        assert APIClient().post("/api/status-page/public/acme/unsubscribe/bogus/").status_code == 404

    def test_opening_mail_links_changes_nothing(self, w, live):  # noqa: F811
        # mail security scanners open every link; only the page's button (POST) may act
        subscribe()
        sub = StatusSubscriber.objects.get()
        assert "/status/acme?confirm=" in mail.outbox[0].body
        r = APIClient().get(f"/api/status-page/public/acme/confirm/{sub.confirm_token}/")
        assert r.status_code == 302 and "?confirm=" in r["Location"]
        sub.refresh_from_db()
        assert not sub.is_active
        APIClient().post(f"/api/status-page/public/acme/confirm/{sub.confirm_token}/")
        APIClient().get(f"/api/status-page/public/acme/unsubscribe/{sub.unsubscribe_token}/")
        sub.refresh_from_db()
        assert sub.is_active

    def test_private_incident_or_disabled_page_sends_nothing(self, w, live):  # noqa: F811
        subscribe()
        sub = StatusSubscriber.objects.get()
        APIClient().post(f"/api/status-page/public/acme/confirm/{sub.confirm_token}/")
        before = len(mail.outbox)
        assert notify.notify_subscribers(w["priv"].id, "new") == 0
        live.patch(f"{BASE}/incidents/{w['pub'].id}/", {"is_public": True}, format="json")
        live.patch(f"{BASE}/settings/", {"is_enabled": False}, format="json")
        assert notify.notify_subscribers(w["pub"].id, "update") == 0
        assert len(mail.outbox) == before
        assert subscribe().status_code == 404

    def test_rate_limits_and_same_answer(self, w, live):  # noqa: F811
        first = subscribe()
        again = subscribe()  # inside the cooldown: no second mail, same answer
        assert again.status_code == 202 and again.content == first.content
        assert len(mail.outbox) == 1
        assert subscribe(email="not-an-email").status_code == 400
        client = APIClient()
        codes = [subscribe(email=f"p{i}@example.test", client=client).status_code for i in range(12)]
        assert 429 in codes and codes.count(202) <= 9
        assert StatusSubscriber.objects.filter(email="ann@example.test").count() == 1

    def test_feed_does_not_expose_subscribers(self, w, live):  # noqa: F811
        subscribe()
        assert "example.test" not in feed().content.decode()


class TestSubscriberChoices:
    def confirm(self):
        for sub in StatusSubscriber.objects.all():
            APIClient().post(f"/api/status-page/public/acme/confirm/{sub.confirm_token}/")

    def test_subscriber_hears_only_about_chosen_components(self, w, live):  # noqa: F811
        api, app = mk_component(live, "API"), mk_component(live, "Mobile app")
        assert subscribe(email="api@example.test").status_code == 202
        APIClient().post(
            "/api/status-page/public/acme/subscribe/", {"email": "app@example.test", "components": [app]}, format="json"
        )
        subscribe(email="all@example.test")
        self.confirm()
        # outsiders' ids are ignored, the choice is stored
        assert [str(c.id) for c in StatusSubscriber.objects.get(email="app@example.test").components.all()] == [app]
        live.patch(f"{BASE}/incidents/{w['pub'].id}/", {"is_public": True, "components": [api]}, format="json")
        PublicIncident.objects.filter(incident=w["pub"]).update(announced_at=None)
        mail.outbox.clear()
        assert notify.notify_subscribers(w["pub"].id, "new") == 2
        assert sorted(m.to[0] for m in mail.outbox) == ["all@example.test", "api@example.test"]

    def test_subscriber_list_is_for_admins_only(self, w, live):  # noqa: F811
        subscribe(email="ann@example.test")
        rows = live.get(f"{BASE}/subscribers/").json()
        assert [(r["email"], r["state"]) for r in rows] == [("ann@example.test", "pending")]
        assert login(w["member"]).get(f"{BASE}/subscribers/").status_code == 403
        assert APIClient().get(f"{BASE}/subscribers/").status_code in (401, 403)
        assert login(w["member"]).delete(f"{BASE}/subscribers/{rows[0]['id']}/").status_code == 403
        assert live.delete(f"{BASE}/subscribers/{rows[0]['id']}/").status_code == 204
        assert live.get(f"{BASE}/subscribers/").json() == []


def test_subscriber_changes_components_with_their_mail_token(w, live):  # noqa: F811
    api = mk_component(live, "API")
    subscribe(email="bob@example.test")
    sub = StatusSubscriber.objects.get()
    url = f"/api/status-page/public/acme/preferences/{sub.unsubscribe_token}/"
    # not before confirming, and never with a wrong token
    assert APIClient().get(url).status_code == 404
    APIClient().post(f"/api/status-page/public/acme/confirm/{sub.confirm_token}/")
    assert APIClient().get(url).json() == {"components": []}
    assert APIClient().patch(url, {"components": [api, "00000000-0000-0000-0000-000000000000"]}, format="json").json() == {
        "components": [api]
    }
    assert APIClient().get("/api/status-page/public/acme/preferences/bogus/").status_code == 404
    # the confirm token is not enough: only the token from status mails works
    assert APIClient().get(f"/api/status-page/public/acme/preferences/{sub.confirm_token}/").status_code == 404


def test_mail_links_go_to_the_web_app(w, live, settings):  # noqa: F811
    # in dev the web app (APP_BASE_URL) and the API (WEB_URL) are on different ports
    settings.APP_BASE_URL, settings.WEB_URL = "http://web.example.test", "http://api.example.test"
    subscribe()
    body = mail.outbox[0].body
    assert "http://web.example.test/status/acme?confirm=" in body
    assert "\n" in body.split("Confirm:")[0].strip()  # paragraphs keep their line breaks
    sub = StatusSubscriber.objects.get()
    r = APIClient().get(f"/api/status-page/public/acme/confirm/{sub.confirm_token}/")
    assert r["Location"].startswith("http://web.example.test/status/acme?confirm=")
