# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.db.models import IssueActivity

from .conftest import checklists_url, client_for, item_detail_url, items_url


@pytest.mark.django_db
def test_adding_checking_and_removing_items_are_recorded(world):
    alice, issue = client_for(world["alice"]), world["issue"]
    cid = alice.post(checklists_url(world), {}, format="json").data["id"]
    item_id = alice.post(items_url(world, cid), {"text": "Deploy"}, format="json").data["items"][0]["id"]
    alice.patch(item_detail_url(world, item_id), {"is_checked": True}, format="json")
    alice.delete(item_detail_url(world, item_id))
    rows = IssueActivity.objects.filter(issue=issue, field="checklist").order_by("created_at")
    assert [(r.verb, r.old_value, r.new_value) for r in rows] == [
        ("created", "", "Deploy"),
        ("updated", "Unchecked: Deploy", "Checked: Deploy"),
        ("deleted", "Deploy", ""),
    ]
    assert all(r.actor == world["alice"] for r in rows)
