

import pytest

from plane.initiatives.tests.conftest import client_for, url

pytestmark = pytest.mark.django_db


def uurl(w, project=None, suffix=""):
    return url(w, f"projects/{(project or w['project']).id}/updates/{suffix}")


def test_member_posts_and_lists_newest_first(world):
    w = world
    c = client_for(w["alice"])
    r = c.post(uurl(w), {"health": "on_track", "text": "Kickoff done"}, format="json")
    assert r.status_code == 201 and r.data["author"]["id"] == str(w["alice"].id)
    c.post(uurl(w), {"health": "at_risk", "text": "Vendor slipped"}, format="json")
    rows = c.get(uurl(w)).data
    assert [x["health"] for x in rows] == ["at_risk", "on_track"]
    assert rows[0]["text"] == "Vendor slipped" and rows[0]["created_at"]


def test_validation(world):
    c = client_for(world["alice"])
    assert c.post(uurl(world), {"health": "great", "text": "x"}, format="json").status_code == 400
    assert c.post(uurl(world), {"text": "x"}, format="json").status_code == 400


def test_guest_and_outsider_and_non_project_member_get_404(world):
    w = world
    client_for(w["alice"]).post(uurl(w), {"health": "on_track", "text": "hi"}, format="json")
    for who in ("guest", "outsider", "peer"):
        c = client_for(w[who])
        assert c.get(uurl(w)).status_code == 404, who
        assert c.post(uurl(w), {"health": "on_track"}, format="json").status_code == 404, who
    # a workspace admin may read and post even without a seat in the project
    assert client_for(w["admin"]).get(uurl(w, w["other"])).status_code == 200


def test_latest_health_per_project(world):
    w = world
    c = client_for(w["alice"])
    c.post(uurl(w), {"health": "on_track", "text": "a"}, format="json")
    c.post(uurl(w), {"health": "off_track", "text": "b"}, format="json")
    health = c.get(url(w, "project-health/")).data
    assert health[str(w["project"].id)]["health"] == "off_track"
    assert str(w["other"].id) not in health  # no update there (and alice is not a member)
    # an admin sees all projects the updates belong to; a peer sees none of this project
    assert client_for(w["admin"]).get(url(w, "project-health/")).data[str(w["project"].id)]["health"] == "off_track"
    assert client_for(w["peer"]).get(url(w, "project-health/")).data == {}
    assert client_for(w["guest"]).get(url(w, "project-health/")).status_code == 404


def test_delete_author_or_admin(world):
    w = world
    r = client_for(w["alice"]).post(uurl(w), {"health": "on_track", "text": "a"}, format="json")
    uid = r.data["id"]
    # a second project member who is neither author nor admin cannot delete
    from plane.db.models import ProjectMember
    ProjectMember.objects.create(project=w["project"], member=w["peer"], role=15, workspace=w["ws"])
    assert client_for(w["peer"]).delete(uurl(w, suffix=f"{uid}/")).status_code == 403
    assert client_for(w["admin"]).delete(uurl(w, suffix=f"{uid}/")).status_code == 204
    assert client_for(w["alice"]).get(uurl(w)).data == []
