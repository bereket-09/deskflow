# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from rest_framework.test import APIClient

from plane.db.models import User, Workspace, WorkspaceMember
from plane.tests.conftest import django_db_setup  # noqa: F401
from plane.tests.conftest_external import mock_celery, mock_redis  # noqa: F401


@pytest.fixture(autouse=True)
def _no_celery(mock_celery):  # noqa: F811
    yield


def make_user(email):
    user = User.objects.create(email=email, username=email.replace("@", "_").replace(".", "_"))
    user.set_password("pw-123456789")
    user.save()
    return user


def client_for(user):
    client = APIClient()
    client.force_login(user)
    return client


@pytest.fixture
def world(db):
    admin = make_user("admin@brand.test")
    member = make_user("member@brand.test")
    guest = make_user("guest@brand.test")
    outsider = make_user("eve@brand.test")
    ws = Workspace.objects.create(name="Brand", owner=admin, slug="brand")
    other = Workspace.objects.create(name="Other", owner=outsider, slug="other")
    for user, role in ((admin, 20), (member, 15), (guest, 5)):
        WorkspaceMember.objects.create(workspace=ws, member=user, role=role)
    WorkspaceMember.objects.create(workspace=other, member=outsider, role=20)
    return {"ws": ws, "other": other, "admin": admin, "member": member, "guest": guest, "outsider": outsider}


def url(slug):
    return f"/api/branding/workspaces/{slug}/"


def public_url(slug):
    return f"/api/branding/public/{slug}/"
