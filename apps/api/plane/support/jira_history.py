# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
Turn a Jira change history into IssueActivity rows (the History tab), without notifications.

`rows_for_history` is pure (no database): it maps one Jira history entry to the rows the web app already
knows how to draw (field names and value formats come from plane/workitems/activity.py and the
activity components in apps/web). `import_histories` writes them with bulk_create and then sets the
Jira dates explicitly, because auto_now_add would otherwise stamp them with today.
"""

import re
from collections import Counter

from django.utils.dateparse import parse_datetime

from plane.db.models import Issue, IssueActivity, State
from plane.support.models import JiraHistoryEntry
from plane.timetracking.duration import format_duration

PRIORITY = {
    "highest": "urgent",
    "blocker": "urgent",
    "critical": "urgent",
    "high": "high",
    "major": "high",
    "medium": "medium",
    "normal": "medium",
    "low": "low",
    "minor": "low",
    "lowest": "low",
    "trivial": "low",
}

# Jira fields with no place in Plane's History: counted, not imported.
SKIPPED = {
    "rank",
    "clasificación",
    "epic child",
    "epic colour",
    "issue color",
    "workflow",
    "timespent",
    "worklogid",
    "worklogtimespent",
    "comment",
    "key",
    "project",
}


def _clean(value):
    return "" if value in (None, "None") else str(value)


def _seconds(value):
    value = _clean(value)
    return format_duration(int(value) // 60) if value.isdigit() else ""


def _names(value):
    return [n.strip() for n in re.split(r"[,\n]+", _clean(value)) if n.strip()]


def _row(field, verb="updated", old="", new="", comment=None, old_id=None, new_id=None):
    return {
        "field": field,
        "verb": verb,
        "old_value": old,
        "new_value": new,
        "comment": comment if comment is not None else f"updated the {(field or '').replace('_', ' ')}",
        "old_identifier": old_id,
        "new_identifier": new_id,
    }


def _set_rows(field, label, old_names, new_names):
    """Multi-valued field: a one-for-one swap is one "changed" row, otherwise one row per value."""
    removed = [n for n in dict.fromkeys(old_names) if n not in new_names]
    added = [n for n in dict.fromkeys(new_names) if n not in old_names]
    if len(removed) == 1 and len(added) == 1:
        return [_row(field, "updated", removed[0], added[0], f"changed {label} from {removed[0]} to {added[0]}")]
    return [_row(field, "deleted", n, "", f"removed {label} {n}") for n in removed] + [
        _row(field, "created", "", n, f"added {label} {n}") for n in added
    ]


class Lookup:
    """What the mapping needs from the database: states of the project, and placeholder users."""

    def __init__(self, people, states_by_name=None):
        self.people = people
        self.states = states_by_name or {}

    def person(self, account_id, name):
        if not account_id:
            return None
        return self.people.for_person({"accountId": account_id, "displayName": name})


def rows_for_item(item, lookup):
    """One changelog item -> list of row dicts (empty when Jira's field has no Plane equivalent)."""
    name = item.get("field", "")
    field_id = item.get("fieldId") or ""
    key = (name if not field_id or field_id.startswith("customfield_") else field_id).lower()
    old, new = _clean(item.get("fromString")), _clean(item.get("toString"))
    if name.lower() in SKIPPED or key in SKIPPED:
        return []

    if key == "status":
        old_state, new_state = lookup.states.get(old.lower()), lookup.states.get(new.lower())
        return [_row("state", "updated", old, new, f"updated the state to {new}", old_state, new_state)]
    if key == "assignee":
        rows = []
        old_user = lookup.person(item.get("tmpFromAccountId") or item.get("from"), old)
        new_user = lookup.person(item.get("tmpToAccountId") or item.get("to"), new)
        if old_user:
            rows.append(_row("assignees", "updated", old_user.display_name, "", "removed the assignee", old_user.id))
        if new_user:
            rows.append(
                _row("assignees", "updated", "", new_user.display_name, "added a new assignee", None, new_user.id)
            )
        return rows
    if key == "reporter":
        lookup.person(item.get("tmpFromAccountId") or item.get("from"), old)
        lookup.person(item.get("tmpToAccountId") or item.get("to"), new)
        return [_row("reporter", "updated", old, new)]
    if key == "priority":
        a, b = PRIORITY.get(old.lower(), "none" if old else ""), PRIORITY.get(new.lower(), "none")
        return [_row("priority", "updated", a, b, f"updated the priority to {b}")]
    if key == "summary":
        return [_row("name", "updated", old, new, f"updated the name to {new}")]
    if key == "description":
        return [_row("description", "updated", "", "", "updated the description")]
    if key == "labels":
        return _label_rows(old.split(), new.split())
    if key == "duedate":
        return [_row("target_date", "updated", _clean(item.get("from")), _clean(item.get("to")))]
    if name.lower() == "start date":
        return [_row("start_date", "updated", _clean(item.get("from")), _clean(item.get("to")))]
    if name.lower() in ("story points", "story point estimate"):
        return [_row("estimate_point", "updated", _clean(item.get("from")), _clean(item.get("to")))]
    if key == "issuetype":
        return [_row("work_type", "updated", old, new, f"changed work type from {old or 'none'} to {new}")]
    if key == "resolution":
        return [_row("resolution", "updated", old, new)]
    if key == "environment":
        return [_row("environment", "updated", old, new)]
    if key == "timeestimate":
        return [_row("remaining_estimate", "updated", _seconds(item.get("from")), _seconds(item.get("to")))]
    if key == "timeoriginalestimate":
        return [_row("original_estimate", "updated", _seconds(item.get("from")), _seconds(item.get("to")))]
    if key == "sprint":
        return _sprint_rows(old, new)
    if key == "components":
        return _set_rows("component", "component", _names(old), _names(new))
    if key == "fixversions":
        return _set_rows("release", "fix version", _names(old), _names(new))
    if key == "versions":
        return _set_rows("affects_version", "affects version", _names(old), _names(new))
    if key == "attachment":
        if new:
            return [_row("attachment", "created", "", new, "uploaded a new attachment")]
        return [_row("attachment", "deleted", old, "", "removed an attachment")]
    if key == "link":
        label = "Link"
        if new:
            return [_row("custom_field", "created", "", new, label)]
        return [_row("custom_field", "deleted", old, "", label)]
    if key in ("parent", "epic link"):
        return [_row("parent", "updated", old, new, f"set the parent to {new}" if new else "removed the parent")]
    return []


def _label_rows(old, new):
    rows = [_row("labels", "updated", n, "", f"removed the label {n}") for n in old if n not in new]
    return rows + [_row("labels", "updated", "", n, f"added a new label {n}") for n in new if n not in old]


def _sprint_rows(old, new):
    removed = [n for n in _names(old) if n not in _names(new)]
    added = [n for n in _names(new) if n not in _names(old)]
    if removed and added:
        return [_row("sprint", "updated", removed[-1], added[-1], f"moved to {added[-1]}")]
    if added:
        return [_row("sprint", "created", "", added[-1], f"moved to {added[-1]}")]
    if removed:
        return [_row("sprint", "deleted", removed[-1], "", f"removed from {removed[-1]}")]
    return []


def rows_for_history(history, lookup):
    """One Jira history entry -> (author User or None, created datetime, [row dicts], Counter of skipped fields)."""
    author = history.get("author") or {}
    user = lookup.person(author.get("accountId"), author.get("displayName"))
    rows, skipped = [], Counter()
    for item in history.get("items", []):
        produced = rows_for_item(item, lookup)
        if produced:
            rows.extend(produced)
        else:
            skipped[item.get("field", "?")] += 1
    return user, parse_datetime(history.get("created", "")), rows, skipped


def states_by_name(project):
    return {s.name.lower(): s.id for s in State.objects.filter(project=project)}


def entry_ids(issue):
    return set(JiraHistoryEntry.objects.filter(activity__issue=issue).values_list("external_id", flat=True))


def import_histories(issue, histories, lookup, created_by=None, created_at=None, dry_run=False):
    """Create the missing activity rows for one issue. Returns (rows_created, skipped Counter)."""
    done = entry_ids(issue)
    pending, skipped = [], Counter()  # (activity, external_id)
    marker = f"{issue.external_id}:created"
    if (
        created_by is not None
        and created_at
        and marker not in done
        and not IssueActivity.objects.filter(issue=issue, verb="created", field__isnull=True).exists()
    ):
        row = _row(None, "created", comment="created the issue")
        pending.append((_activity(issue, created_by, created_at, row), marker))
    for history in histories:
        user, when, rows, skip = rows_for_history(history, lookup)
        skipped.update(skip)
        for n, row in enumerate(rows):
            external = f"{history['id']}:{n}"
            if external not in done and when:
                pending.append((_activity(issue, user, when, row), external))
    if dry_run or not pending:
        return len(pending), skipped
    IssueActivity.objects.bulk_create([a for a, _ in pending], batch_size=500)
    # auto_now / auto_now_add stamped "today" on insert; put the Jira dates back (bulk_update does not call pre_save).
    for activity, _ in pending:
        activity.created_at = activity.updated_at = activity.jira_created
    IssueActivity.objects.bulk_update([a for a, _ in pending], ["created_at", "updated_at"], batch_size=500)
    JiraHistoryEntry.objects.bulk_create(
        [JiraHistoryEntry(activity=a, external_id=e) for a, e in pending],
        batch_size=500,
    )
    return len(pending), skipped


def _activity(issue, actor, when, row):
    activity = IssueActivity(
        issue=issue,
        project_id=issue.project_id,
        workspace_id=issue.workspace_id,
        actor=actor,
        epoch=int(when.timestamp()),
        **row,
    )
    activity.jira_created = when  # re-applied after bulk_create, whose pre_save stamps "now"
    return activity


def undo(workspace, project_identifier=None):
    """Delete every history row this import made. Returns the number removed."""
    entries = JiraHistoryEntry.objects.filter(activity__workspace=workspace)
    if project_identifier:
        entries = entries.filter(activity__project__identifier=project_identifier)
    ids = list(entries.values_list("activity_id", flat=True))
    entries.delete(soft=False)
    IssueActivity.all_objects.filter(pk__in=ids).delete()
    return len(ids)


def issues_by_key(workspace, project_identifier=None):
    qs = Issue.objects.filter(workspace=workspace, external_source="jira")
    if project_identifier:
        qs = qs.filter(project__identifier=project_identifier)
    return {i.external_id: i for i in qs.select_related("project")}
