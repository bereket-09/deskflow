# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Jira import extensions: children of open epics (additive, idempotent), duplicate people merged, boards and logos."""

import json

import pytest
from django.core.management import call_command

from plane.db.models import CycleIssue, Issue, IssueComment, Project, User, Workspace, WorkspaceMember
from plane.support.jira_people import PlaceholderUsers, merge_duplicates
from plane.tests.conftest import django_db_setup  # noqa: F401
from plane.tests.conftest_external import mock_celery, mock_redis  # noqa: F401


@pytest.fixture(autouse=True)
def _no_celery(mock_celery):  # noqa: F811
    yield


def raw(key, kind="Task", status="To Do", category="new", parent=None, epic_link=None, sprints=None):
    fields = {
        "summary": f"Item {key}",
        "status": {"name": status, "statusCategory": {"key": category}},
        "issuetype": {"name": kind, "hierarchyLevel": 1 if kind == "Epic" else 0, "subtask": kind == "Sub-task"},
        "priority": {"name": "Medium"},
        "created": "2026-01-01T10:00:00.000+0000",
        "updated": "2026-01-02T10:00:00.000+0000",
        "customfield_1": epic_link,
        "customfield_2": sprints,
        "labels": [],
    }
    if parent:
        fields["parent"] = {"key": parent}
    return {"key": key, "self": "https://x.atlassian.net/rest/api/2/issue/1", "fields": fields}


@pytest.fixture
def world(db, tmp_path):
    owner = User.objects.create(email="owner@team.test", username="owner")
    ws = Workspace.objects.create(name="Team", owner=owner, slug="team")
    export = tmp_path / "export" / "CTM"
    export.mkdir(parents=True)
    sprint = {"id": 7, "name": "Sprint 7", "state": "active", "originBoardId": 1}
    issues = [
        raw("CTM-1", "Epic", "In Progress", "indeterminate"),
        raw(
            "CTM-2", "Story", epic_link="CTM-1", sprints=[{"id": 5, "state": "closed"}, {"id": 6, "state": "closed"}]
        ),  # child of the open epic, not in a sprint
        raw("CTM-3", "Sub-task", parent="CTM-2"),  # sub-task of that child
        raw("CTM-4", "Epic", "Done", "done"),  # closed epic: its children are not wanted
        raw("CTM-5", "Story", epic_link="CTM-4"),
        raw("CTM-6", "Task", sprints=[{"id": 7, "state": "active"}]),
    ]
    (export / "issues.json").write_text(json.dumps(issues))
    (export / "project.json").write_text(json.dumps({"name": "Contoso", "key": "CTM"}))
    (export / "fields.json").write_text(json.dumps({"customfield_1": "Epic Link", "customfield_2": "Sprint"}))
    older = [
        {
            "id": n,
            "name": f"Sprint {n}",
            "state": "closed",
            "originBoardId": 1,
            "startDate": f"2025-1{n - 4}-01T00:00:00.000Z",
        }
        for n in (5, 6)
    ]
    (export / "sprints.json").write_text(json.dumps([*older, sprint]))
    (export / "boards.json").write_text(json.dumps([{"id": 1, "location": {"projectKey": "CTM"}}]))
    return {"ws": ws, "export": str(tmp_path / "export")}


def keys(project="CTM"):
    return set(Issue.objects.filter(project__identifier=project).values_list("external_id", flat=True))


def run(world, *extra):
    call_command("import_jira", world["export"], "CTM", "--workspace", "team", "--no-attachments", *extra)


def test_children_of_open_epics_are_added_once(world):
    run(world, "--active-sprints-only")
    assert keys() == {"CTM-1", "CTM-6"}  # open epic + the item in the active sprint
    run(world, "--add-epic-children", "--dry-run")
    assert keys() == {"CTM-1", "CTM-6"}  # dry run changes nothing
    run(world, "--add-epic-children")
    assert keys() == {"CTM-1", "CTM-2", "CTM-3", "CTM-6"}  # children and their sub-tasks; closed epic's story is not
    child = Issue.objects.get(external_id="CTM-2")
    assert child.parent.external_id == "CTM-1"
    assert Issue.objects.get(external_id="CTM-3").parent.external_id == "CTM-2"
    run(world, "--add-epic-children")
    assert Issue.objects.filter(project__identifier="CTM").count() == 4  # idempotent


def person(account, name):
    return {"accountId": account, "displayName": name}


def test_duplicate_people_are_merged_and_stay_merged(world):
    ws = world["ws"]
    people = PlaceholderUsers(ws)
    keep = people.for_person(person("5fb29aaa", "Isaac Murillo"))
    dup = User.objects.create(
        email="020-7e99@jira-import.invalid", username="jira-020-7e99", display_name="Isaac Murillo"
    )
    WorkspaceMember.objects.create(workspace=ws, member=dup, role=15)
    project = Project.objects.create(name="P", identifier="P", workspace=ws)
    issue = Issue.objects.create(name="x", project=project, workspace=ws)
    comment = IssueComment.objects.create(
        issue=issue,
        project=project,
        workspace=ws,
        actor=dup,
        comment_html=f'<mention-component id="{dup.pk}"></mention-component>',
    )
    assert merge_duplicates(dry_run=True)[0]["merge"] == dup.email
    assert IssueComment.objects.get(pk=comment.pk).actor_id == dup.pk  # dry run changes nothing

    merge_duplicates()
    comment.refresh_from_db()
    assert comment.actor_id == keep.pk
    assert str(keep.pk) in comment.comment_html and str(dup.pk) not in comment.comment_html
    dup.refresh_from_db()
    assert dup.is_active is False
    assert merge_duplicates() == []  # idempotent
    # the importer meets the legacy account again: still one person
    assert PlaceholderUsers(ws).for_person(person("020-7e99", "Isaac Murillo")).pk == keep.pk
    assert User.objects.filter(display_name="Isaac Murillo", is_active=True).count() == 1


def test_sprint_history_keeps_one_active_link(world):
    from plane.support.management.commands.fix_sprint_links import fix

    run(world, "--active-sprints-only")
    run(world, "--add-epic-children")
    child = Issue.objects.get(external_id="CTM-2")
    active = CycleIssue.objects.filter(issue=child)
    assert active.count() == 1 and active.get().cycle.name == "Sprint 6"  # the current (latest) sprint
    history = CycleIssue._base_manager.filter(issue=child, deleted_at__isnull=False)
    assert [h.cycle.name for h in history] == ["Sprint 5"]  # the earlier sprint is kept as history
    run(world, "--add-epic-children")
    assert CycleIssue._base_manager.filter(issue=child).count() == 2  # re-run adds nothing

    # an old import that left two active links is repaired: latest sprint stays
    old = history.get().cycle
    CycleIssue._base_manager.filter(issue=child, cycle=old).update(deleted_at=None)
    assert fix(dry_run=True)[:2] == (1, 1) and CycleIssue.objects.filter(issue=child).count() == 2
    assert fix()[:2] == (1, 1)
    assert CycleIssue.objects.get(issue=child).cycle.name == "Sprint 6"
    assert fix()[:2] == (0, 0)


# ---------------------------------------------------------------- full history, board by board


def add_project(world, key, issues):
    export = __import__("pathlib").Path(world["export"]) / key
    export.mkdir(parents=True, exist_ok=True)
    (export / "issues.json").write_text(json.dumps(issues))
    (export / "project.json").write_text(json.dumps({"name": key, "key": key}))
    (export / "fields.json").write_text(json.dumps({"customfield_1": "Epic Link", "customfield_2": "Sprint"}))
    (export / "sprints.json").write_text("[]")
    (export / "boards.json").write_text("[]")


def linked(a, b):
    from plane.db.models import IssueRelation
    from django.db.models import Q

    x, y = Issue.objects.get(external_id=a), Issue.objects.get(external_id=b)
    return IssueRelation.objects.filter(Q(issue=x, related_issue=y) | Q(issue=y, related_issue=x)).exists()


def with_link(item, target):
    item["fields"]["issuelinks"] = [{"type": {"name": "Relates"}, "outwardIssue": {"key": target}}]
    return item


def test_add_missing_fills_an_earlier_partial_import_without_touching_it(world):
    run(world, "--active-sprints-only")
    kept = Issue.objects.get(external_id="CTM-6")
    Issue.objects.filter(pk=kept.pk).update(name="Renamed in Plane")
    run(world, "--add-missing")
    assert keys() == {"CTM-1", "CTM-2", "CTM-3", "CTM-4", "CTM-5", "CTM-6"}
    assert Issue.objects.get(pk=kept.pk).name == "Renamed in Plane"  # existing items untouched
    assert Issue.objects.get(external_id="CTM-5").parent.external_id == "CTM-4"
    run(world, "--add-missing")
    assert Issue.objects.filter(project__identifier="CTM").count() == 6  # idempotent


def test_links_to_a_board_imported_in_an_earlier_run_are_kept(world):
    add_project(world, "ABC", [raw("ABC-1")])
    call_command("import_jira", world["export"], "ABC", "--workspace", "team", "--no-attachments")
    issues = json.loads((__import__("pathlib").Path(world["export"]) / "CTM" / "issues.json").read_text())
    with_link(issues[5], "ABC-1")
    (__import__("pathlib").Path(world["export"]) / "CTM" / "issues.json").write_text(json.dumps(issues))
    run(world)
    assert linked("CTM-6", "ABC-1")


def test_relink_adds_links_to_boards_imported_later(world):
    add_project(world, "ABC", [with_link(raw("ABC-1"), "CTM-6")])
    call_command("import_jira", world["export"], "ABC", "--workspace", "team", "--no-attachments")
    run(world)  # CTM arrives after ABC was imported; ABC-1's link could not be made back then...
    call_command("import_jira", world["export"], "ABC", "CTM", "--workspace", "team", "--relink")
    assert linked("ABC-1", "CTM-6")
    call_command("import_jira", world["export"], "ABC", "CTM", "--workspace", "team", "--relink")
    from plane.db.models import IssueRelation

    assert IssueRelation.objects.count() == 1


def test_attachments_not_downloaded_yet_stay_listed_on_the_item(world, monkeypatch):
    from pathlib import Path

    from plane.db.models import FileAsset

    monkeypatch.setattr(
        "plane.support.management.commands.import_jira.S3Storage",
        lambda: type("S", (), {"upload_file": lambda self, *a, **k: True})(),
    )
    issues = json.loads((Path(world["export"]) / "CTM" / "issues.json").read_text())
    issues[5]["fields"]["attachment"] = [
        {"id": 1, "filename": "recent.png", "mimeType": "image/png"},
        {"id": 2, "filename": "old-contract.pdf", "mimeType": "application/pdf"},
    ]
    (Path(world["export"]) / "CTM" / "issues.json").write_text(json.dumps(issues))
    (Path(world["export"]) / "CTM" / "attachments").mkdir()
    (Path(world["export"]) / "CTM" / "attachments" / "1_recent.png").write_bytes(b"png")  # only this one downloaded
    call_command("import_jira", world["export"], "CTM", "--workspace", "team")
    item = Issue.objects.get(external_id="CTM-6")
    assert list(FileAsset.objects.filter(issue=item).values_list("attributes__name", flat=True)) == ["recent.png"]
    assert "old-contract.pdf" in item.description_html and "kept in Jira" in item.description_html
    assert "recent.png" not in item.description_html
