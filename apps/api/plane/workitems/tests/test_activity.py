# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.db.models import IssueActivity
from plane.workitems.models import CustomField

from .conftest import client_for, wi_url


def rows(issue, field):
    return list(IssueActivity.objects.filter(issue=issue, field=field).order_by("created_at"))


def patch(world, issue, body, who="alice"):
    r = client_for(world[who]).patch(wi_url(world, f"issues/{issue.id}/fields/"), body, format="json")
    assert r.status_code == 200, r.content
    return r


@pytest.mark.django_db
class TestFieldHistory:
    def test_fix_version_change_records_old_and_new(self, world):
        admin, issue = client_for(world["admin"]), world["issue"]
        v1 = admin.post(wi_url(world, "versions/"), {"name": "1.2"}).json()
        v2 = admin.post(wi_url(world, "versions/"), {"name": "1.3"}).json()
        patch(world, issue, {"fix_version_ids": [v1["id"]]})
        patch(world, issue, {"fix_version_ids": [v2["id"]]})
        first, second = rows(issue, "release")
        assert (first.verb, first.old_value, first.new_value) == ("created", "", "1.2")
        assert (second.verb, second.old_value, second.new_value) == ("updated", "1.2", "1.3")
        assert second.actor == world["alice"]
        assert second.comment == "changed fix version from 1.2 to 1.3"

    def test_components_added_and_removed(self, world):
        admin, issue = client_for(world["admin"]), world["issue"]
        ocs = admin.post(wi_url(world, "components/"), {"name": "OCS"}).json()
        api = admin.post(wi_url(world, "components/"), {"name": "API"}).json()
        patch(world, issue, {"component_ids": [ocs["id"], api["id"]]})
        patch(world, issue, {"component_ids": [ocs["id"]]})
        got = [(r.verb, r.old_value, r.new_value) for r in rows(issue, "component")]
        assert sorted(got[:2]) == [("created", "", "API"), ("created", "", "OCS")]
        assert got[2] == ("deleted", "API", "")

    def test_environment_reporter_and_custom_field(self, world):
        issue = world["issue"]
        field = client_for(world["admin"]).post(
            wi_url(world, "fields/"), {"name": "Customer", "field_type": "text"}, format="json"
        )
        assert field.status_code == 201, field.content
        field_id = field.json()["id"]
        patch(world, issue, {"environment": "UAT", "reporter_id": str(world["bob"].id), "custom": {field_id: "ACME"}})
        patch(world, issue, {"custom": {field_id: "Globex"}})
        patch(world, issue, {"custom": {field_id: "Globex"}})  # unchanged: no new row
        assert [(r.old_value, r.new_value) for r in rows(issue, "environment")] == [("", "UAT")]
        assert [r.new_value for r in rows(issue, "reporter")] == [world["bob"].display_name]
        custom = rows(issue, "custom_field")
        assert [(r.comment, r.old_value, r.new_value) for r in custom] == [
            ("Customer", "", "ACME"),
            ("Customer", "ACME", "Globex"),
        ]
        assert str(custom[0].new_identifier) == field_id
        assert CustomField.objects.filter(pk=field_id).exists()
