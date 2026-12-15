# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Jira change history lands in the History tab: right actor, Jira dates, UI-known fields, no notifications."""

import json
from datetime import datetime, timezone

import pytest
from django.core.management import call_command

from plane.db.models import Issue, IssueActivity, Notification, Project, State, User, Workspace
from plane.support.jira_history import PRIORITY, rows_for_item
from plane.support.models import JiraHistoryEntry
from plane.tests.conftest import django_db_setup  # noqa: F401
from plane.tests.conftest_external import mock_celery, mock_redis  # noqa: F401

ANA = {"accountId": "acc-ana", "displayName": "Ana Smith"}
BOB = {"accountId": "acc-bob", "displayName": "Bob Jones"}


@pytest.fixture(autouse=True)
def _no_celery(mock_celery):  # noqa: F811
    yield


def history(hid, when, author, *items):
    return {"id": hid, "created": when, "author": author, "items": list(items)}


def item(field, frm="", to="", **extra):
    return {"field": field, "fromString": frm, "toString": to, "from": frm, "to": to, **extra}


@pytest.fixture
def world(db, tmp_path):
    owner = User.objects.create(email="owner@team.test", username="owner")
    ws = Workspace.objects.create(name="Team", owner=owner, slug="team")
    project = Project.objects.create(name="Customer", identifier="CTM", workspace=ws)
    todo = State.objects.create(name="To Do", group="unstarted", project=project, workspace=ws, default=True)
    done = State.objects.create(name="Done", group="completed", project=project, workspace=ws)
    issue = Issue.objects.create(
        name="Item", project=project, workspace=ws, external_source="jira", external_id="CTM-9"
    )
    changelog = [
        history(
            "100",
            "2023-03-01T10:00:00.000+0000",
            ANA,
            item("status", "To Do", "Done", fieldId="status"),
            item("priority", "Medium", "Highest", fieldId="priority"),
            item("Rank", "", "Ranked lower", fieldId="customfield_10011"),
        ),
        history(
            "101",
            "2023-03-02T10:00:00.000+0000",
            BOB,
            item(
                "assignee",
                "Ana Smith",
                "Bob Jones",
                fieldId="assignee",
                tmpFromAccountId="acc-ana",
                tmpToAccountId="acc-bob",
            ),
            item("Sprint", "Sprint 1", "Sprint 2", fieldId="customfield_10010"),
        ),
    ]
    export = tmp_path / "export"
    (export / "CTM").mkdir(parents=True)
    (export / "CTM" / "changelogs.json").write_text(json.dumps({"CTM-9": changelog}))
    (export / "CTM" / "issues.json").write_text(
        json.dumps([{"key": "CTM-9", "fields": {"created": "2023-02-01T09:00:00.000+0000", "reporter": ANA}}])
    )
    return {"ws": ws, "issue": issue, "todo": todo, "done": done, "export": str(export)}


def run(world, *extra):
    call_command("import_jira_history", world["export"], "--workspace", "team", *extra)


def rows(world):
    return list(IssueActivity.objects.filter(issue=world["issue"]).order_by("created_at", "field"))


def test_import_creates_dated_rows_by_the_right_people(world):
    run(world)
    got = rows(world)
    fields = [r.field for r in got]
    assert fields == [None, "priority", "state", "assignees", "assignees", "sprint"]
    created = got[0]
    assert created.verb == "created" and created.actor.display_name == "Ana Smith"
    assert created.created_at == datetime(2023, 2, 1, 9, 0, tzinfo=timezone.utc)
    state = next(r for r in got if r.field == "state")
    assert (state.old_value, state.new_value) == ("To Do", "Done")
    assert state.old_identifier == world["todo"].id and state.new_identifier == world["done"].id
    assert state.created_at == datetime(2023, 3, 1, 10, 0, tzinfo=timezone.utc)
    assert state.epoch == int(state.created_at.timestamp()) and state.updated_at == state.created_at
    assert next(r for r in got if r.field == "priority").new_value == "urgent"
    added = [r for r in got if r.field == "assignees" and r.new_value]
    assert added[0].new_value == "Bob Jones" and added[0].actor.display_name == "Bob Jones"
    assert added[0].new_identifier == User.objects.get(display_name="Bob Jones").id
    assert all(r.verb in ("created", "updated", "deleted") for r in got)


def test_placeholder_users_are_reused_and_rank_is_skipped(world, capsys):
    run(world)
    assert User.objects.filter(email="acc-ana@jira-import.invalid").count() == 1
    assert not IssueActivity.objects.filter(issue=world["issue"], field__icontains="rank").exists()
    assert "Rank: 1" in capsys.readouterr().out


def test_second_run_adds_nothing_and_undo_removes_only_import_rows(world):
    own = IssueActivity.objects.create(
        issue=world["issue"], project=world["issue"].project, workspace=world["ws"], verb="updated", field="name"
    )
    run(world)
    first = IssueActivity.objects.count()
    run(world)
    assert IssueActivity.objects.count() == first
    call_command("import_jira_history", "--workspace", "team", "--undo")
    assert list(IssueActivity.objects.filter(issue=world["issue"])) == [own]
    assert JiraHistoryEntry.objects.count() == 0


def test_dry_run_changes_nothing_and_sends_no_notifications(world):
    run(world, "--dry-run")
    assert IssueActivity.objects.filter(issue=world["issue"]).count() == 0
    run(world)
    assert Notification.objects.count() == 0


def test_existing_created_row_is_not_duplicated(world):
    IssueActivity.objects.create(
        issue=world["issue"],
        project=world["issue"].project,
        workspace=world["ws"],
        verb="created",
        comment="created the issue",
    )
    run(world)
    assert IssueActivity.objects.filter(issue=world["issue"], verb="created", field__isnull=True).count() == 1


def test_field_mapping_uses_names_the_web_app_renders():
    class Lookup:
        states = {}

        def person(self, *args):
            return None

    lookup = Lookup()
    assert rows_for_item(item("summary", "A", "B", fieldId="summary"), lookup)[0]["field"] == "name"
    assert rows_for_item(item("duedate", "", "2023-08-18", fieldId="duedate"), lookup)[0]["new_value"] == "2023-08-18"
    labels = rows_for_item(item("labels", "a b", "b c", fieldId="labels"), lookup)
    assert [(r["field"], r["old_value"], r["new_value"]) for r in labels] == [("labels", "a", ""), ("labels", "", "c")]
    comp = rows_for_item(item("Component", "", "Gui", fieldId="components"), lookup)[0]
    assert (comp["field"], comp["verb"], comp["new_value"]) == ("component", "created", "Gui")
    assert rows_for_item(item("timeestimate", "", "86400", fieldId="timeestimate"), lookup)[0]["new_value"] == "3d"
    assert rows_for_item(item("Link", "", "This work item blocks CTM-2"), lookup)[0]["comment"] == "Link"
    assert rows_for_item(item("WorklogId", "", "5"), lookup) == []
    assert PRIORITY["highest"] == "urgent"


def test_plain_names_get_chips_from_the_original_account_ids(world):
    from plane.support.jira_links import LinkContext, restore_people
    from plane.support.jira_people import PlaceholderUsers

    original = (
        '<p><a class="user-hover" href="https://x.atlassian.net/secure/ViewProfile.jspa?accountId=712020%3Asem-1" '
        'rel="712020:sem-1">Sem Demoen</a> asked</p>'
    )
    ctx = LinkContext(world["ws"])
    assert restore_people("<p>Sem Demoen asked</p>", original, ctx)[1] == 0  # no placeholder yet, nothing invented
    html, added = restore_people(
        "<p>Sem Demoen asked</p>", original, ctx, PlaceholderUsers(world["ws"], ctx.importer_users)
    )
    user = User.objects.get(display_name="Sem Demoen")
    assert added == 1 and f'entity_identifier="{user.id}"' in html and 'entity_name="user_mention"' in html
    assert "Sem Demoen asked" not in html
