# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.agile.tests.conftest import client_for, url
from plane.db.models import IssueActivity


def sprint_rows(issue):
    return [
        (r.verb, r.old_value, r.new_value, r.actor)
        for r in IssueActivity.objects.filter(issue=issue, field="sprint").order_by("created_at")
    ]


@pytest.mark.django_db
def test_moving_between_sprints_and_backlog_is_recorded(world):
    w = world
    item = w["issue"]("a")
    alice = client_for(w["alice"])
    move = lambda to: alice.post(url(w, "backlog/move/"), {"issue_ids": [str(item.id)], "to": to}, format="json")
    assert move(str(w["active"].id)).status_code == 200
    assert move(str(w["future"].id)).status_code == 200
    assert move(str(w["future"].id)).status_code == 200  # same sprint again: nothing to record
    assert move("backlog").status_code == 200
    assert sprint_rows(item) == [
        ("created", "", "Sprint 1", w["alice"]),
        ("updated", "Sprint 1", "Sprint 2", w["alice"]),
        ("deleted", "Sprint 2", "", w["alice"]),
    ]


@pytest.mark.django_db
def test_completing_a_sprint_records_carry_over(world):
    w = world
    open_item = w["issue"]("open", cycle=w["active"])
    done_item = w["issue"]("done", state=w["done"], cycle=w["active"])
    r = client_for(w["admin"]).post(
        url(w, f"sprints/{w['active'].id}/complete/"), {"move_open_to": str(w["future"].id)}, format="json"
    )
    assert r.status_code == 200, r.content
    assert sprint_rows(open_item) == [("updated", "Sprint 1", "Sprint 2", w["admin"])]
    assert sprint_rows(done_item) == []
