# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.agile.tests.conftest import client_for


@pytest.mark.django_db
def test_active_sprints_lists_running_sprints_with_progress(world):
    world["issue"]("a", cycle=world["active"])
    world["issue"]("b", state=world["done"], cycle=world["active"])
    world["issue"]("c", cycle=world["future"])
    res = client_for(world["alice"]).get(f"/api/agile/workspaces/{world['ws'].slug}/active-sprints/")
    assert res.status_code == 200
    rows = res.json()
    assert [r["name"] for r in rows] == ["Sprint 1"]
    assert (rows[0]["total"], rows[0]["done"]) == (2, 1)
    assert rows[0]["project"]["identifier"] == "APP"


@pytest.mark.django_db
def test_guests_and_non_members_see_no_sprints(world):
    assert client_for(world["guest"]).get(f"/api/agile/workspaces/{world['ws'].slug}/active-sprints/").status_code == 404
    assert client_for(world["outsider"]).get(f"/api/agile/workspaces/{world['ws'].slug}/active-sprints/").json() == []
