# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Fork: new project members open Work items grouped by sprint, like a Jira backlog."""

from datetime import timedelta

from plane.db.models import ProjectMember
from plane.db.models.issue import get_default_display_filters

SPRINT_VIEW = {"group_by": "cycle", "order_by": "sort_order", "show_empty_groups": False}


def apply_sprint_view_default(prop):
    """Give an untouched user-properties row the sprint view. A row the user has saved is left alone."""
    filters = prop.display_filters or {}
    untouched = prop.updated_at - prop.created_at < timedelta(milliseconds=1)  # never saved since it was created
    if not untouched or filters.get("group_by") or filters.get("layout", "list") != "list":
        return prop
    is_member = ProjectMember.objects.filter(
        project_id=prop.project_id, member_id=prop.user_id, role__gte=15, is_active=True
    ).exists()
    if not is_member:
        return prop
    prop.display_filters = {**get_default_display_filters(), **filters, **SPRINT_VIEW}
    prop.save(update_fields=["display_filters", "updated_at"])
    return prop
