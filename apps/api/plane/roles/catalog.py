# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The permissions a custom role can grant, and what the built-in Plane roles already allow.

Built-in roles are not rows: Admin, Member and Guest keep their normal Plane behaviour. The sets below are
what the fork's enforced checks treat as the built-in answer, chosen to match what each role could do before
custom roles existed, so nothing changes for people without a custom role.
"""

ADMIN, MEMBER, GUEST = 20, 15, 5

# key, label, description, enforced server-side today
PERMISSIONS = [
    ("create_items", "Create work items", "Add new work items to the project.", True),
    ("edit_any_item", "Edit any work item", "Without this, only items assigned to you or created by you can be edited.", True),
    ("delete_items", "Delete work items", "Delete work items created by others. People can always delete their own.", True),
    ("transition_items", "Move items between statuses", "Change an item's status.", True),
    ("log_work_for_others", "Log work for others", "Log, edit and delete work entries on behalf of other people.", True),
    # fork: timesheet approvals
    ("approve_time", "Approve timesheets", "Approve or reject other people's work log entries.", True),
    ("manage_sprints", "Manage sprints", "Create, edit, start, complete and delete sprints.", True),
    ("manage_versions", "Manage versions", "Create, edit, release and delete versions.", True),
    ("manage_components", "Manage components", "Create, edit and delete components.", True),
    ("comment", "Comment", "Write comments on work items.", True),
    ("see_internal_comments", "See internal comments", "Read comments marked internal.", True),
    ("manage_project_settings", "Manage project settings", "Change project details, states and labels.", True),
]
KEYS = [p[0] for p in PERMISSIONS]

BUILTIN = {
    ADMIN: set(KEYS),
    MEMBER: {"create_items", "edit_any_item", "transition_items", "manage_sprints", "comment", "see_internal_comments"},
    GUEST: {"create_items", "comment"},
}
BUILTIN_NAMES = {ADMIN: "Admin", MEMBER: "Member", GUEST: "Guest"}


# --- Restricted fields -------------------------------------------------------------------------------------------
# A custom role can mark fields read-only (visible, not editable) or hidden (left out of API responses and the
# sidebar). key, label, the work item API keys it covers.
FIELDS = [
    ("priority", "Priority", ("priority",)),
    ("story_points", "Story points / estimate", ("point", "estimate_point")),
    ("dates", "Start and due dates", ("start_date", "target_date")),
    ("assignees", "Assignees", ("assignee_ids", "assignees")),
    ("labels", "Labels", ("label_ids", "labels")),
    ("time_tracking", "Time tracking (estimates and work logs)", ()),
    ("customer", "Customer fields (customer, impact, ticket details)", ()),
]
FIELD_KEYS = [f[0] for f in FIELDS]
FIELD_API_KEYS = {key: keys for key, _label, keys in FIELDS}
FIELD_MODES = ("readonly", "hidden")
