# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
fork: nested pages (sub-pages).

A page can be nested under another page of the same project that the caller can
see. The project list stays top-level only, ``?parent=<id>`` lists the direct
sub-pages, and every page reports how many visible sub-pages it has.
"""

from unittest.mock import patch
from uuid import uuid4

import pytest
from rest_framework import status

from plane.db.models import Page, Project, ProjectMember, ProjectPage, User


def _user(prefix):
    suffix = uuid4().hex[:8]
    return User.objects.create(email=f"{prefix}-{suffix}@plane.so", username=f"{prefix}_{suffix}")


def _project(workspace, identifier, members):
    project = Project.objects.create(name=f"{identifier} project", identifier=identifier, workspace=workspace)
    for member in members:
        ProjectMember.objects.create(workspace=workspace, project=project, member=member, role=20)
    return project


def _page(project, owner, name, parent=None, access=Page.PUBLIC_ACCESS):
    page = Page.objects.create(workspace=project.workspace, owned_by=owner, name=name, access=access, parent=parent)
    ProjectPage.objects.create(workspace=project.workspace, project=project, page=page)
    return page


def _url(workspace, project, page=None):
    base = f"/api/workspaces/{workspace.slug}/projects/{project.id}/pages/"
    return f"{base}{page.id}/" if page else base


@pytest.fixture
def scope(db, workspace, create_user):
    other = _user("other")
    project = _project(workspace, "SUB", [create_user, other])
    other_project = _project(workspace, "OTH", [create_user])
    root = _page(project, create_user, "Root")
    return {"other": other, "project": project, "other_project": other_project, "root": root}


@pytest.mark.contract
class TestSubPages:
    @pytest.mark.django_db
    def test_create_sub_page_sets_parent_and_is_retrievable(self, session_client, workspace, scope):
        with patch("plane.app.views.page.base.page_transaction"):
            response = session_client.post(
                _url(workspace, scope["project"]),
                {"name": "Child", "parent": str(scope["root"].id)},
                format="json",
            )
        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["parent"] == scope["root"].id
        child = Page.objects.get(pk=response.data["id"])
        assert child.parent_id == scope["root"].id

        detail = session_client.get(_url(workspace, scope["project"], child), {"track_visit": "false"})
        assert detail.status_code == status.HTTP_200_OK
        assert detail.data["parent"] == scope["root"].id

    @pytest.mark.django_db
    def test_list_is_top_level_with_sub_page_count(self, session_client, workspace, create_user, scope):
        _page(scope["project"], create_user, "Child 1", parent=scope["root"])
        _page(scope["project"], create_user, "Child 2", parent=scope["root"])
        archived = _page(scope["project"], create_user, "Archived child", parent=scope["root"])
        Page.objects.filter(pk=archived.pk).update(archived_at="2024-01-01")

        response = session_client.get(_url(workspace, scope["project"]))
        assert response.status_code == status.HTTP_200_OK
        assert [p["name"] for p in response.data] == ["Root"]
        assert response.data[0]["sub_pages_count"] == 2

    @pytest.mark.django_db
    def test_parent_filter_lists_direct_children_only(self, session_client, workspace, create_user, scope):
        child = _page(scope["project"], create_user, "Child", parent=scope["root"])
        _page(scope["project"], create_user, "Grandchild", parent=child)

        response = session_client.get(_url(workspace, scope["project"]), {"parent": str(scope["root"].id)})
        assert response.status_code == status.HTTP_200_OK
        assert [p["name"] for p in response.data] == ["Child"]
        assert response.data[0]["sub_pages_count"] == 1

    @pytest.mark.django_db
    def test_parent_filter_with_invalid_id_returns_nothing(self, session_client, workspace, scope):
        response = session_client.get(_url(workspace, scope["project"]), {"parent": "not-a-uuid"})
        assert response.status_code == status.HTTP_200_OK
        assert response.data == []

    @pytest.mark.django_db
    def test_private_sub_pages_of_others_are_hidden(self, session_client, workspace, scope):
        _page(scope["project"], scope["other"], "Secret child", parent=scope["root"], access=Page.PRIVATE_ACCESS)

        response = session_client.get(_url(workspace, scope["project"]), {"parent": str(scope["root"].id)})
        assert response.data == []
        listing = session_client.get(_url(workspace, scope["project"]))
        assert listing.data[0]["sub_pages_count"] == 0

    @pytest.mark.django_db
    def test_cannot_nest_under_page_of_another_project(self, session_client, workspace, create_user, scope):
        foreign_parent = _page(scope["other_project"], create_user, "Elsewhere")
        response = session_client.post(
            _url(workspace, scope["project"]),
            {"name": "Child", "parent": str(foreign_parent.id)},
            format="json",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert not Page.objects.filter(name="Child").exists()

    @pytest.mark.django_db
    def test_cannot_nest_under_someone_elses_private_page(self, session_client, workspace, scope):
        private = _page(scope["project"], scope["other"], "Private", access=Page.PRIVATE_ACCESS)
        response = session_client.post(
            _url(workspace, scope["project"]),
            {"name": "Child", "parent": str(private.id)},
            format="json",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    @pytest.mark.django_db
    def test_cannot_nest_under_unknown_or_malformed_parent(self, session_client, workspace, scope):
        for parent in (str(uuid4()), "not-a-uuid"):
            response = session_client.post(
                _url(workspace, scope["project"]), {"name": "Child", "parent": parent}, format="json"
            )
            assert response.status_code == status.HTTP_400_BAD_REQUEST

    @pytest.mark.django_db
    def test_update_rejects_cycles_and_cross_project_parent(self, session_client, workspace, create_user, scope):
        child = _page(scope["project"], create_user, "Child", parent=scope["root"])
        foreign_parent = _page(scope["other_project"], create_user, "Elsewhere")

        # root under its own child would create a cycle
        response = session_client.patch(
            _url(workspace, scope["project"], scope["root"]), {"parent": str(child.id)}, format="json"
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        # a page under itself
        response = session_client.patch(
            _url(workspace, scope["project"], child), {"parent": str(child.id)}, format="json"
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        # a parent from another project
        response = session_client.patch(
            _url(workspace, scope["project"], child), {"parent": str(foreign_parent.id)}, format="json"
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        child.refresh_from_db()
        scope["root"].refresh_from_db()
        assert child.parent_id == scope["root"].id
        assert scope["root"].parent_id is None
