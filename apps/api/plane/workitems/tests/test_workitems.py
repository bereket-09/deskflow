# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.db.models import Issue, IssueActivity
from plane.workitems.models import IssueRelease

from .conftest import client_for, wi_url


def types_by_name(w):
    data = client_for(w["alice"]).get(wi_url(w, "config/")).json()
    return {t["name"]: t for t in data["types"]}


@pytest.mark.django_db
class TestTypes:
    def test_config_lists_jira_defaults(self, world):
        types = types_by_name(world)
        assert {"Epic", "Story", "Task", "Bug", "Sub-task"} <= set(types)
        assert types["Epic"]["is_epic"] and types["Epic"]["level"] == 1
        assert types["Sub-task"]["level"] == -1

    def test_new_items_default_to_task_and_subtask_under_task(self, world):
        types = types_by_name(world)
        parent = Issue.objects.create(name="Parent", project=world["project"], workspace=world["ws"])
        parent.refresh_from_db()
        assert str(parent.type_id) == types["Task"]["id"]
        child = Issue.objects.create(name="Child", project=world["project"], workspace=world["ws"], parent=parent)
        child.refresh_from_db()
        assert str(child.type_id) == types["Sub-task"]["id"]

    def test_change_type_records_activity(self, world):
        types = types_by_name(world)
        issue = world["issue"]
        r = client_for(world["alice"]).patch(
            wi_url(world, f"issues/{issue.id}/fields/"), {"type_id": types["Bug"]["id"]}, format="json"
        )
        assert r.status_code == 200, r.content
        issue.refresh_from_db()
        assert str(issue.type_id) == types["Bug"]["id"]
        assert IssueActivity.objects.filter(issue=issue, field="work_type", new_value="Bug").exists()

    def test_hierarchy_rules(self, world):
        types = types_by_name(world)
        c = client_for(world["alice"])
        issue = world["issue"]
        # A sub-task needs a parent
        r = c.patch(wi_url(world, f"issues/{issue.id}/fields/"), {"type_id": types["Sub-task"]["id"]}, format="json")
        assert r.status_code == 400 and "parent" in str(r.json()["type_id"])
        # An epic cannot have a parent
        child = Issue.objects.create(name="C", project=world["project"], workspace=world["ws"], parent=issue)
        r = c.patch(wi_url(world, f"issues/{child.id}/fields/"), {"type_id": types["Epic"]["id"]}, format="json")
        assert r.status_code == 400
        # Under an epic, a story is fine
        Issue.objects.filter(pk=issue.pk).update(type_id=types["Epic"]["id"])
        r = c.patch(wi_url(world, f"issues/{child.id}/fields/"), {"type_id": types["Story"]["id"]}, format="json")
        assert r.status_code == 200, r.content

    def test_unknown_type_rejected(self, world):
        r = client_for(world["alice"]).patch(
            wi_url(world, f"issues/{world['issue'].id}/fields/"),
            {"type_id": "00000000-0000-0000-0000-000000000000"},
            format="json",
        )
        assert r.status_code == 400

    def test_admin_enables_extra_type(self, world):
        assert client_for(world["alice"]).post(wi_url(world, "types/"), {"name": "Change request"}).status_code == 403
        r = client_for(world["admin"]).post(wi_url(world, "types/"), {"name": "Change request"})
        assert r.status_code == 201 and r.json()["icon"] == "change"
        assert "Change request" in types_by_name(world)


@pytest.mark.django_db
class TestReleasesAndComponents:
    def test_release_lifecycle_and_fix_version(self, world):
        admin = client_for(world["admin"])
        v1 = admin.post(wi_url(world, "versions/"), {"name": "1.0", "release_date": "2026-12-20"}).json()
        v2 = admin.post(wi_url(world, "versions/"), {"name": "1.1"}).json()
        assert admin.post(wi_url(world, "versions/"), {"name": "1.0"}).status_code == 400
        issue = world["issue"]
        r = client_for(world["alice"]).patch(
            wi_url(world, f"issues/{issue.id}/fields/"),
            {"fix_version_ids": [v1["id"]], "affects_version_ids": [v2["id"]]},
            format="json",
        )
        assert r.status_code == 200
        assert r.json()["fix_version_ids"] == [v1["id"]] and r.json()["affects_version_ids"] == [v2["id"]]
        # Release 1.0 and move its open items to 1.1
        r = admin.patch(
            wi_url(world, f"versions/{v1['id']}/"), {"status": "released", "move_open_to": v2["id"]}, format="json"
        )
        assert r.status_code == 200 and r.json()["released_at"]
        assert IssueRelease.objects.filter(issue=issue, version_id=v2["id"], kind="fix").exists()
        assert not IssueRelease.objects.filter(issue=issue, version_id=v1["id"], kind="fix").exists()

    def test_members_cannot_manage_releases(self, world):
        assert client_for(world["alice"]).post(wi_url(world, "versions/"), {"name": "x"}).status_code == 403

    def test_release_from_other_project_rejected(self, world):
        other = client_for(world["admin"]).post(wi_url(world, "versions/", world["other"]), {"name": "s"}).json()
        r = client_for(world["admin"]).patch(
            wi_url(world, f"issues/{world['issue'].id}/fields/"), {"fix_version_ids": [other["id"]]}, format="json"
        )
        assert r.status_code == 400

    def test_components_and_filter(self, world):
        admin = client_for(world["admin"])
        comp = admin.post(wi_url(world, "components/"), {"name": "Backend", "lead_id": str(world["alice"].id)}).json()
        assert comp["lead_id"] == str(world["alice"].id)
        assert (
            admin.post(wi_url(world, "components/"), {"name": "X", "lead_id": str(world["outsider"].id)}).status_code
            == 400
        )
        admin.patch(
            wi_url(world, f"issues/{world['issue'].id}/fields/"), {"component_ids": [comp["id"]]}, format="json"
        )
        bulk = client_for(world["alice"]).get(wi_url(world, "issue-fields/")).json()
        assert bulk["components"][str(world["issue"].id)] == [comp["id"]]
        from plane.utils.filters.filterset import IssueFilterSet

        fs = IssueFilterSet(data={"component_id__in": comp["id"]}, queryset=Issue.issue_objects.all())
        assert list(fs.qs.values_list("id", flat=True)) == [world["issue"].id]


@pytest.mark.django_db
class TestResolutionAndCustomFields:
    def test_resolution_environment_reporter(self, world):
        c = client_for(world["alice"])
        url = wi_url(world, f"issues/{world['issue'].id}/fields/")
        r = c.patch(
            url, {"resolution": "Fixed", "environment": "prod eu-1", "reporter_id": str(world["bob"].id)}, format="json"
        )
        assert r.status_code == 200
        body = r.json()
        assert body["resolution"] == "Fixed" and body["resolved_at"] and body["reporter_id"] == str(world["bob"].id)
        assert c.patch(url, {"resolution": "Nope"}, format="json").status_code == 400
        assert c.patch(url, {"reporter_id": str(world["outsider"].id)}, format="json").status_code == 400

    @pytest.mark.parametrize(
        "ftype,options,good,bad",
        [
            ("number", [], "4.5", "abc"),
            ("date", [], "2026-12-03", "03/12/2026"),
            ("checkbox", [], True, "maybe"),
            ("url", [], "https://example.com/x", "javascript:alert(1)"),
            ("select", [{"id": "a", "label": "Yes"}], "a", "z"),
            ("multi_select", [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}], ["a", "b"], ["a", "q"]),
        ],
    )
    def test_custom_field_validation(self, world, ftype, options, good, bad):
        field = client_for(world["admin"]).post(
            wi_url(world, "fields/"), {"name": f"F {ftype}", "field_type": ftype, "options": options}, format="json"
        )
        assert field.status_code == 201, field.content
        fid = field.json()["id"]
        url = wi_url(world, f"issues/{world['issue'].id}/fields/")
        c = client_for(world["alice"])
        r = c.patch(url, {"custom": {fid: good}}, format="json")
        assert r.status_code == 200, r.content
        assert c.patch(url, {"custom": {fid: bad}}, format="json").status_code == 400
        assert c.patch(url, {"custom": {fid: None}}, format="json").json()["custom"] == {}

    def test_select_needs_options(self, world):
        r = client_for(world["admin"]).post(
            wi_url(world, "fields/"), {"name": "S", "field_type": "select"}, format="json"
        )
        assert r.status_code == 400


@pytest.mark.django_db
class TestAccess:
    def test_outsiders_and_guests_get_404(self, world):
        for who in ("outsider", "guest"):
            c = client_for(world[who])
            assert c.get(wi_url(world, f"issues/{world['issue'].id}/fields/")).status_code == 404
        assert client_for(world["outsider"]).get(wi_url(world, "config/")).status_code == 404

    def test_board_guest_gets_customer_config_only(self, world):
        # customers on their own board see work types and customer-visible fields, never versions/components
        r = client_for(world["guest"]).get(wi_url(world, "config/"))
        assert r.status_code == 200
        assert r.data["versions"] == [] and r.data["components"] == []

    def test_item_from_other_project_404(self, world):
        r = client_for(world["admin"]).get(wi_url(world, f"issues/{world['secret'].id}/fields/"))
        assert r.status_code == 404
