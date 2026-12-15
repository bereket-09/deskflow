# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.agile.tests.conftest import client_for


def props_url(w):
    return f"/api/workspaces/{w['ws'].slug}/projects/{w['project'].id}/user-properties/"


@pytest.mark.django_db
def test_new_member_opens_work_items_grouped_by_sprint(world):
    res = client_for(world["alice"]).get(props_url(world))
    assert res.status_code == 200
    assert res.json()["display_filters"]["group_by"] == "cycle"


@pytest.mark.django_db
def test_saved_choice_is_kept(world):
    c = client_for(world["alice"])
    c.get(props_url(world))
    c.patch(props_url(world), {"display_filters": {"group_by": None, "layout": "list"}}, format="json")
    assert c.get(props_url(world)).json()["display_filters"]["group_by"] is None


@pytest.mark.django_db
def test_guests_keep_plain_list(world):
    res = client_for(world["guest"]).get(props_url(world))
    assert res.json()["display_filters"]["group_by"] is None
