# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest

from plane.db.models import Issue
from plane.utils.filters.filterset import IssueFilterSet
from plane.workitems.models import CustomField, CustomFieldValue


def _ids(**data):
    return set(IssueFilterSet(data=data, queryset=Issue.issue_objects.all()).qs.values_list("name", flat=True))


@pytest.fixture
def items(world):
    p, ws = world["project"], world["ws"]
    a = Issue.objects.create(name="Fix login redirect", project=p, workspace=ws)
    b = Issue.objects.create(name="Invoice export", project=p, workspace=ws)
    c = Issue.objects.create(name="Dark mode", project=p, workspace=ws)
    env = CustomField.objects.create(
        project=p,
        workspace=ws,
        name="Env",
        field_type="select",
        options=[{"id": "prod", "label": "Prod"}, {"id": "uat", "label": "UAT"}],
    )
    tags = CustomField.objects.create(
        project=p,
        workspace=ws,
        name="Areas",
        field_type="multi_select",
        options=[{"id": "ui", "label": "UI"}, {"id": "api", "label": "API"}],
    )
    CustomFieldValue.objects.create(issue=a, field=env, value="prod", project=p, workspace=ws)
    CustomFieldValue.objects.create(issue=b, field=env, value="uat", project=p, workspace=ws)
    CustomFieldValue.objects.create(issue=b, field=tags, value=["ui", "api"], project=p, workspace=ws)
    CustomFieldValue.objects.create(issue=c, field=tags, value=["ui"], project=p, workspace=ws)
    return {"a": a, "b": b, "c": c, "env": env, "tags": tags}


@pytest.mark.django_db
class TestQuickFilters:
    def test_search_by_title_and_key(self, world, items):
        assert _ids(search__in="redirect") == {"Fix login redirect"}
        assert _ids(search__in="invoice,dark") == {"Invoice export", "Dark mode"}
        key = f"APP-{items['b'].sequence_id}"
        assert _ids(search__in=key.lower()) == {"Invoice export"}
        assert _ids(search__in=str(items["c"].sequence_id)) == {"Dark mode"}
        assert _ids(search__in="OTHER-%s" % items["c"].sequence_id) == set()

    def test_custom_field_select(self, world, items):
        assert _ids(field_value__in=f"{items['env'].id}:prod") == {"Fix login redirect"}
        both = f"{items['env'].id}:prod,{items['env'].id}:uat"
        assert _ids(field_value__in=both) == {"Fix login redirect", "Invoice export"}

    def test_custom_field_multi_select(self, world, items):
        assert _ids(field_value__in=f"{items['tags'].id}:api") == {"Invoice export"}
        assert _ids(field_value__in=f"{items['tags'].id}:ui") == {"Invoice export", "Dark mode"}

    def test_bad_custom_field_value_matches_nothing(self, world, items):
        assert _ids(field_value__in="not-a-uuid:prod") == set()


@pytest.mark.django_db
class TestDateAndUserFieldFilters:
    @pytest.fixture
    def dated(self, world):
        p, ws = world["project"], world["ws"]
        due = CustomField.objects.create(project=p, workspace=ws, name="Go live", field_type="date")
        owner = CustomField.objects.create(project=p, workspace=ws, name="Owner", field_type="user")
        rows = {}
        for name, day in (("Early", "2026-01-10"), ("Mid", "2026-02-15"), ("Late", "2026-03-20")):
            issue = Issue.objects.create(name=name, project=p, workspace=ws)
            CustomFieldValue.objects.create(issue=issue, field=due, value=day, project=p, workspace=ws)
            rows[name] = issue
        CustomFieldValue.objects.create(issue=rows["Mid"], field=owner, value=str(world["alice"].id), project=p, workspace=ws)
        Issue.objects.create(name="No date", project=p, workspace=ws)
        return {"due": due, "owner": owner}

    def test_date_before_after_between(self, world, dated):
        f = dated["due"].id
        assert _ids(field_value__in=f"{f}:before:2026-02-15") == {"Early", "Mid"}
        assert _ids(field_value__in=f"{f}:after:2026-02-16") == {"Late"}
        assert _ids(field_value__in=f"{f}:between:2026-02-01..2026-03-01") == {"Mid"}
        assert _ids(field_value__in=f"{f}:before:not-a-date") == set()

    def test_user_field_is_me(self, world, dated):
        assert _ids(field_value__in=f"{dated['owner'].id}:{world['alice'].id}") == {"Mid"}

    def test_bulk_fields_carry_labels_for_board_and_backlog_filters(self, world):
        from plane.db.models import IssueLabel, Label
        from plane.workitems.tests.conftest import client_for, wi_url

        p, ws = world["project"], world["ws"]
        issue = Issue.objects.create(name="Labelled", project=p, workspace=ws)
        label = Label.objects.create(name="urgent-fix", project=p, workspace=ws)
        IssueLabel.objects.create(issue=issue, label=label, project=p, workspace=ws)
        res = client_for(world["alice"]).get(wi_url(world, "issue-fields/"))
        assert res.status_code == 200
        assert res.json()["labels"] == {str(issue.id): [str(label.id)]}


@pytest.mark.django_db
class TestSavedJqlFilterInPlace:
    def test_saved_filter_narrows_and_hides_others_private_filters(self, world):
        from crum import impersonate

        from plane.jql.models import SavedFilter

        p, ws = world["project"], world["ws"]
        Issue.objects.create(name="Pay invoice bug", project=p, workspace=ws)
        Issue.objects.create(name="Other thing", project=p, workspace=ws)
        mine = SavedFilter.objects.create(
            workspace=ws, project=p, owner=world["alice"], name="Invoices", jql='summary ~ "invoice"', shared="private"
        )
        with impersonate(world["alice"]):
            assert _ids(saved_filter_id__in=str(mine.id)) == {"Pay invoice bug"}
        with impersonate(world["bob"]):  # somebody else's private filter matches nothing
            assert _ids(saved_filter_id__in=str(mine.id)) == set()

    def test_bulk_fields_list_items_of_a_saved_filter(self, world):
        from plane.jql.models import SavedFilter
        from plane.workitems.tests.conftest import client_for, wi_url

        p, ws = world["project"], world["ws"]
        hit = Issue.objects.create(name="Pay invoice bug", project=p, workspace=ws)
        Issue.objects.create(name="Other thing", project=p, workspace=ws)
        mine = SavedFilter.objects.create(
            workspace=ws, project=p, owner=world["alice"], name="Invoices", jql='summary ~ "invoice"', shared="private"
        )
        url = wi_url(world, "issue-fields/")
        assert client_for(world["alice"]).get(url).json().get("saved_filter_items") is None
        res = client_for(world["alice"]).get(url, {"saved_filter": str(mine.id)})
        assert res.json()["saved_filter_items"] == [str(hit.id)]
        assert client_for(world["alice"]).get(url, {"saved_filter": "nope"}).status_code == 400
