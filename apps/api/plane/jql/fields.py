# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Canonical JQL field registry, aliases, and operator definitions."""

from dataclasses import dataclass

EQ_OPS = ("=", "!=", "IN", "NOT IN", "IS EMPTY", "IS NOT EMPTY")
TEXT_OPS = ("~", "!~", "=", "!=", "IN", "NOT IN", "IS EMPTY", "IS NOT EMPTY")
FULLTEXT_OPS = ("~", "!~", "=", "!=", "IS EMPTY", "IS NOT EMPTY")
DESC_OPS = ("~", "!~", "=", "!=", "IS EMPTY", "IS NOT EMPTY")
ORD_OPS = ("=", "!=", "IN", "NOT IN", ">", ">=", "<", "<=", "IS EMPTY", "IS NOT EMPTY")
ALL_STR_OPS = ("=", "!=", "IN", "NOT IN", "~", "!~", "IS EMPTY", "IS NOT EMPTY")
KEY_OPS = ("=", "!=", "IN", "NOT IN", "~", "!~", ">", ">=", "<", "<=", "IS EMPTY", "IS NOT EMPTY")


@dataclass(frozen=True)
class FieldSpec:
    name: str
    label: str
    field_type: str
    operators: tuple[str, ...]
    aliases: tuple[str, ...] = ()
    sortable: bool = False
    quote_name: bool = False


FIELD_SPECS: tuple[FieldSpec, ...] = (
    FieldSpec("project", "Project", "project", ALL_STR_OPS, sortable=True),
    FieldSpec("key", "Key", "key", KEY_OPS, aliases=("issuekey",), sortable=True),
    FieldSpec("summary", "Summary", "text", TEXT_OPS, sortable=True),
    FieldSpec("description", "Description", "text", DESC_OPS, sortable=False),
    FieldSpec("text", "Text", "fulltext", FULLTEXT_OPS, sortable=False),
    FieldSpec("status", "Status", "status", ALL_STR_OPS, sortable=True),
    FieldSpec("statusCategory", "Status Category", "status_category", EQ_OPS, sortable=True),
    FieldSpec("assignee", "Assignee", "user", ALL_STR_OPS, sortable=True),
    FieldSpec("reporter", "Reporter", "user", ALL_STR_OPS, sortable=True),
    FieldSpec("creator", "Creator", "user", ALL_STR_OPS, sortable=True),
    FieldSpec("type", "Type", "issue_type", ALL_STR_OPS, aliases=("issuetype",), sortable=True),
    FieldSpec("priority", "Priority", "priority", ORD_OPS, sortable=True),
    FieldSpec("labels", "Labels", "label", ALL_STR_OPS, aliases=("label",), sortable=False),
    FieldSpec("sprint", "Sprint", "sprint", ALL_STR_OPS, sortable=False),
    FieldSpec("parent", "Parent", "issue_ref", ALL_STR_OPS, sortable=False),
    FieldSpec(
        "epic",
        "Epic Link",
        "issue_ref",
        ALL_STR_OPS,
        aliases=("epic link",),
        sortable=False,
    ),
    FieldSpec("fixVersion", "Fix Version", "version", ALL_STR_OPS, sortable=False),
    FieldSpec(
        "affectedVersion",
        "Affected Version",
        "version",
        ALL_STR_OPS,
        aliases=("affectsversion",),
        sortable=False,
    ),
    FieldSpec("component", "Component", "component", ALL_STR_OPS, sortable=False),
    FieldSpec("resolution", "Resolution", "resolution", ALL_STR_OPS, sortable=True),
    FieldSpec("created", "Created", "datetime", ORD_OPS, sortable=True),
    FieldSpec("updated", "Updated", "datetime", ORD_OPS, sortable=True),
    FieldSpec("resolved", "Resolved", "datetime", ORD_OPS, sortable=True),
    FieldSpec("due", "Due Date", "date", ORD_OPS, aliases=("duedate",), sortable=True),
    FieldSpec("watcher", "Watcher", "user", ALL_STR_OPS, aliases=("watchers",), sortable=False),
    FieldSpec(
        "estimate",
        "Story Points",
        "number",
        ORD_OPS,
        aliases=("story points",),
        sortable=True,
    ),
)

FIELD_BY_LOWER: dict[str, FieldSpec] = {}
for _spec in FIELD_SPECS:
    FIELD_BY_LOWER[_spec.name.lower()] = _spec
    for _alias in _spec.aliases:
        FIELD_BY_LOWER[_alias.lower()] = _spec


def resolve_field(name: str) -> FieldSpec | None:
    return FIELD_BY_LOWER.get(name.strip().lower())


FUNCTIONS = (
    {"name": "currentUser()", "description": "Currently logged-in user", "types": ["user"]},
    {"name": "membersOf()", "description": 'Active members of a project, e.g. membersOf("APP")', "types": ["user"]},
    {"name": "openSprints()", "description": "Active and planned sprints", "types": ["sprint"]},
    {"name": "closedSprints()", "description": "Completed sprints", "types": ["sprint"]},
    {"name": "futureSprints()", "description": "Planned sprints not yet started", "types": ["sprint"]},
    {"name": "now()", "description": "Current date and time", "types": ["datetime", "date"]},
    {"name": "startOfDay()", "description": "Start of today, or startOfDay(-1)", "types": ["datetime", "date"]},
    {"name": "endOfDay()", "description": "End of today, or endOfDay(+1)", "types": ["datetime", "date"]},
    {"name": "startOfWeek()", "description": "Start of current week (Monday)", "types": ["datetime", "date"]},
    {"name": "startOfMonth()", "description": "Start of current month", "types": ["datetime", "date"]},
)
