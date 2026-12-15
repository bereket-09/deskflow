# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Jira work types on Plane's IssueType tables: defaults, hierarchy rules and the default type for new items."""

from django.db import transaction

from plane.db.models.issue_type import IssueType, ProjectIssueType

EPIC_LEVEL, STANDARD_LEVEL, SUBTASK_LEVEL = 1, 0, -1

# name, icon key (rendered by the web WorkTypeIcon), colour, hierarchy level, description
DEFAULT_TYPES = [
    ("Epic", "epic", "#904EE2", EPIC_LEVEL, "A large body of work broken down into stories, tasks and bugs."),
    ("Story", "story", "#63BA3C", STANDARD_LEVEL, "A feature or requirement from the user's point of view."),
    ("Task", "task", "#4BADE8", STANDARD_LEVEL, "A piece of work to do."),
    ("Bug", "bug", "#E5493A", STANDARD_LEVEL, "A problem that stops something from working as it should."),
    ("Sub-task", "subtask", "#4BADE8", SUBTASK_LEVEL, "A smaller piece of work inside a story, task or bug."),
]
# Extra types common in Jira projects; created on demand by the importer or an admin.
EXTRA_TYPES = {
    "Change request": ("change", "#FF991F", STANDARD_LEVEL, "A requested change to agreed scope or behaviour."),
    "New Feature": ("feature", "#36B37E", STANDARD_LEVEL, "A new capability."),
    "Research/Analysis": ("research", "#8777D9", STANDARD_LEVEL, "Investigation before committing to a solution."),
    "Summary": ("summary", "#6B778C", STANDARD_LEVEL, "A roll-up of related work."),
    "Improvement": ("improvement", "#36B37E", STANDARD_LEVEL, "An improvement to something that exists."),
    "Incident": ("incident", "#DE350B", STANDARD_LEVEL, "Service disruption."),
    "Service request": ("service", "#00B8D9", STANDARD_LEVEL, "A request from a customer."),
}
DEFAULT_TYPE_NAME = "Task"
SUBTASK_TYPE_NAME = "Sub-task"


def _create(workspace, name, icon, color, level, description, is_default=False):
    return IssueType.objects.create(
        workspace=workspace,
        name=name,
        description=description,
        logo_props={"icon": icon, "color": color},
        is_epic=level == EPIC_LEVEL,
        is_default=is_default,
        level=level,
    )


def workspace_type(workspace, name):
    """Find or create a work type by name (case-insensitive) in the workspace."""
    found = IssueType.objects.filter(workspace=workspace, name__iexact=name).first()
    if found:
        return found
    defaults = {n: (i, c, lv, d) for n, i, c, lv, d in DEFAULT_TYPES} | EXTRA_TYPES
    match = next((v for k, v in defaults.items() if k.lower() == name.lower()), None)
    icon, color, level, description = match or ("task", "#4BADE8", STANDARD_LEVEL, "")
    return _create(workspace, name, icon, color, level, description)


@transaction.atomic
def ensure_project_types(project):
    """Make sure the five Jira defaults exist in the workspace and are enabled on the project. Cheap when done."""
    enabled = set(ProjectIssueType.objects.filter(project=project).values_list("issue_type__name", flat=True))
    if all(name in enabled for name, *_ in DEFAULT_TYPES):
        return
    for name, icon, color, level, description in DEFAULT_TYPES:
        issue_type = IssueType.objects.filter(workspace_id=project.workspace_id, name=name).first() or _create(
            project.workspace, name, icon, color, level, description, is_default=name == DEFAULT_TYPE_NAME
        )
        enable_type(project, issue_type)


def enable_type(project, issue_type):
    ProjectIssueType.objects.get_or_create(
        project=project,
        issue_type=issue_type,
        defaults={"level": int(issue_type.level) + 1, "is_default": issue_type.name == DEFAULT_TYPE_NAME},
    )


def project_types(project):
    ensure_project_types(project)
    return list(
        IssueType.objects.filter(
            project_issue_types__project=project,
            project_issue_types__deleted_at__isnull=True,
            is_active=True,
        )
        .order_by("-level", "name")
        .distinct()
    )


def default_type_for(project, parent_type=None):
    """Jira default: a Task, or a Sub-task when created under a story / task / bug."""
    types = {t.name: t for t in project_types(project)}
    if parent_type is not None and not parent_type.is_epic and parent_type.level >= STANDARD_LEVEL:
        return types.get(SUBTASK_TYPE_NAME)
    return types.get(DEFAULT_TYPE_NAME)


def hierarchy_error(issue_type, parent_type, has_children_level=None):
    """Return a message when the type does not fit Jira's hierarchy, else None.

    Epic → Story / Task / Bug (and other standard types) → Sub-task.
    """
    if issue_type is None:
        return None
    level = issue_type.level
    if level >= EPIC_LEVEL and parent_type is not None:
        return "An epic cannot have a parent. Remove the parent first."
    if level <= SUBTASK_LEVEL:
        if parent_type is None:
            return "A sub-task needs a parent story, task or bug. Set the parent first."
        if parent_type.is_epic or parent_type.level <= SUBTASK_LEVEL:
            return "A sub-task's parent must be a story, task or bug."
    if (
        level == STANDARD_LEVEL
        and parent_type is not None
        and not parent_type.is_epic
        and parent_type.level <= STANDARD_LEVEL
    ):
        return "A story, task or bug can only sit under an epic. Make it a sub-task instead."
    if has_children_level is not None and has_children_level >= level:
        return "This item has children at the same level. Move them first."
    return None
