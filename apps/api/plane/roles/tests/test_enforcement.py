# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""One fail-before/pass-after pair per enforced permission, plus the built-in roles staying as they were."""

import pytest

from plane.db.models import Issue
from plane.roles.tests.conftest import assign_issue, client_for, grant
from plane.timetracking.models import WorkLog
from plane.workitems.models import Component, Release

pytestmark = pytest.mark.django_db


def base(w):
    return f"/api/workitems/workspaces/{w['ws'].slug}/projects/{w['project'].id}"


def sprints(w):
    return f"/api/agile/workspaces/{w['ws'].slug}/projects/{w['project'].id}/sprints/"


def issues_url(w, pk=None):
    root = f"/api/workspaces/{w['ws'].slug}/projects/{w['project'].id}/issues/"
    return root + (f"{pk}/" if pk else "")


def logs_url(w):
    return f"/api/time/workspaces/{w['ws'].slug}/projects/{w['project'].id}/issues/{w['issue'].id}/worklogs/"


# manage_sprints

def test_sprints_denied_without_permission(world):
    r = client_for(world["holder"]).post(sprints(world), {"name": "S1"}, format="json")
    assert r.status_code == 403


def test_sprints_allowed_with_permission(world):
    grant(world, "manage_sprints")
    r = client_for(world["holder"]).post(sprints(world), {"name": "S1"}, format="json")
    assert r.status_code == 201


def test_sprints_builtin_member_unchanged(world):
    assert client_for(world["plain"]).post(sprints(world), {"name": "S1"}, format="json").status_code == 201


# manage_versions / manage_components

def test_versions_denied_without_permission_even_if_components_granted(world):
    grant(world, "manage_components")
    r = client_for(world["holder"]).post(f"{base(world)}/versions/", {"name": "1.0"}, format="json")
    assert r.status_code == 403


def test_versions_allowed_with_permission(world):
    grant(world, "manage_versions")
    c = client_for(world["holder"])
    r = c.post(f"{base(world)}/versions/", {"name": "1.0"}, format="json")
    assert r.status_code == 201
    pk = r.json()["id"]
    assert c.patch(f"{base(world)}/versions/{pk}/", {"description": "x"}, format="json").status_code == 200
    assert c.delete(f"{base(world)}/versions/{pk}/").status_code == 204
    assert not Release.objects.filter(pk=pk).exists()


def test_components_denied_then_allowed(world):
    c = client_for(world["holder"])
    assert c.post(f"{base(world)}/components/", {"name": "API"}, format="json").status_code == 403
    grant(world, "manage_components")
    r = c.post(f"{base(world)}/components/", {"name": "API"}, format="json")
    assert r.status_code == 201
    pk = r.json()["id"]
    assert c.patch(f"{base(world)}/components/{pk}/", {"description": "x"}, format="json").status_code == 200
    assert c.delete(f"{base(world)}/components/{pk}/").status_code == 204
    assert Component.objects.filter(project=world["project"]).count() == 0


def test_versions_builtin_roles_unchanged(world):
    assert client_for(world["plain"]).post(f"{base(world)}/versions/", {"name": "1"}, format="json").status_code == 403
    assert client_for(world["padmin"]).post(f"{base(world)}/versions/", {"name": "1"}, format="json").status_code == 201


# log_work_for_others

def test_log_for_others_denied_without_permission(world):
    r = client_for(world["holder"]).post(
        logs_url(world), {"time_spent": "1h", "user_id": str(world["plain"].id)}, format="json"
    )
    assert r.status_code == 403
    assert WorkLog.objects.count() == 0


def test_log_for_others_allowed_with_permission(world):
    grant(world, "log_work_for_others")
    c = client_for(world["holder"])
    r = c.post(logs_url(world), {"time_spent": "1h", "user_id": str(world["plain"].id)}, format="json")
    assert r.status_code == 201
    log = WorkLog.objects.get()
    assert log.user_id == world["plain"].id
    # and may fix other people's entries
    assert c.delete(f"{logs_url(world)}{log.id}/").status_code == 200


def test_log_for_self_needs_no_permission_and_others_entries_stay_protected(world):
    c = client_for(world["holder"])
    assert c.post(logs_url(world), {"time_spent": "1h"}, format="json").status_code == 201
    other = client_for(world["plain"]).post(logs_url(world), {"time_spent": "30m"}, format="json").json()["log"]["id"]
    assert c.delete(f"{logs_url(world)}{other}/").status_code == 403


def test_log_for_non_member_rejected(world):
    grant(world, "log_work_for_others")
    from plane.roles.tests.conftest import make_user

    stranger = make_user("stranger@team.test")
    r = client_for(world["holder"]).post(
        logs_url(world), {"time_spent": "1h", "user_id": str(stranger.id)}, format="json"
    )
    assert r.status_code == 400


# edit_any_item

def test_edit_other_items_denied_without_permission(world):
    r = client_for(world["holder"]).patch(issues_url(world, world["issue"].id), {"name": "renamed"}, format="json")
    assert r.status_code == 403
    world["issue"].refresh_from_db()
    assert world["issue"].name == "Fix login"


def test_edit_own_assigned_item_allowed_without_permission(world):
    assign_issue(world, world["holder"])
    r = client_for(world["holder"]).patch(issues_url(world, world["issue"].id), {"name": "renamed"}, format="json")
    assert r.status_code == 204


def test_edit_any_item_allowed_with_permission(world):
    grant(world, "edit_any_item")
    r = client_for(world["holder"]).patch(issues_url(world, world["issue"].id), {"name": "renamed"}, format="json")
    assert r.status_code == 204


def test_edit_builtin_member_unchanged(world):
    r = client_for(world["plain"]).patch(issues_url(world, world["issue"].id), {"name": "renamed"}, format="json")
    assert r.status_code == 204


# delete_items

def test_delete_denied_without_permission(world):
    r = client_for(world["holder"]).delete(issues_url(world, world["issue"].id))
    assert r.status_code == 403
    assert Issue.objects.filter(pk=world["issue"].id).exists()


def test_delete_allowed_with_permission(world):
    grant(world, "delete_items")
    r = client_for(world["holder"]).delete(issues_url(world, world["issue"].id))
    assert r.status_code == 204
    assert not Issue.objects.filter(pk=world["issue"].id).exists()


def test_delete_builtin_roles_unchanged(world):
    assert client_for(world["plain"]).delete(issues_url(world, world["issue"].id)).status_code == 403
    assert client_for(world["padmin"]).delete(issues_url(world, world["issue"].id)).status_code == 204


def test_delete_own_item_always_allowed(world):
    mine = Issue.objects.create(name="mine", project=world["project"], workspace=world["ws"])
    Issue.objects.filter(pk=mine.pk).update(created_by=world["holder"])
    assert client_for(world["holder"]).delete(issues_url(world, mine.id)).status_code == 204


def test_workspace_admin_can_still_delete(world):
    from plane.db.models import ProjectMember

    ProjectMember.objects.create(project=world["project"], member=world["wsadmin"], role=15, workspace=world["ws"])
    assert client_for(world["wsadmin"]).delete(issues_url(world, world["issue"].id)).status_code == 204


# create_items

def test_create_denied_when_role_lacks_permission(world):
    r = client_for(world["holder"]).post(issues_url(world), {"name": "New"}, format="json")
    assert r.status_code == 403


def test_create_allowed_with_permission(world):
    grant(world, "create_items")
    r = client_for(world["holder"]).post(issues_url(world), {"name": "New"}, format="json")
    assert r.status_code == 201


# stale role: moving someone to another built-in role switches the custom role off

def test_custom_role_ignored_after_builtin_role_change(world):
    from plane.db.models import ProjectMember

    ProjectMember.objects.filter(member=world["holder"], project=world["project"]).update(role=20)
    assert client_for(world["holder"]).post(f"{base(world)}/versions/", {"name": "9"}, format="json").status_code == 201
