# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""History rows (IssueActivity) for the fields the fork added: who changed what, and when."""

# Python imports
import json

# Django imports
from django.utils import timezone

# Module imports
from plane.db.models import Issue, IssueActivity


def record_activity(
    issue,
    actor,
    field,
    old="",
    new="",
    verb="updated",
    comment=None,
    old_identifier=None,
    new_identifier=None,
):
    """Write one history row. old/new are shown as text; identifiers link to the related record."""
    now = timezone.now()
    row = IssueActivity.objects.create(
        issue=issue,
        project_id=issue.project_id,
        workspace_id=issue.workspace_id,
        actor=actor,
        verb=verb,
        field=field,
        old_value=old or "",
        new_value=new or "",
        old_identifier=old_identifier,
        new_identifier=new_identifier,
        comment=comment if comment is not None else f"updated the {field.replace('_', ' ')}",
        epoch=int(now.timestamp()),
    )
    Issue.objects.filter(pk=issue.pk).update(updated_at=now)
    return row


def record_set_change(issue, actor, field, old_names, new_names, label=None):
    """Multi-valued field (components, versions): added and removed values become separate rows.

    One value swapped for another reads as a single "changed from A to B" row."""
    label = label or field.replace("_", " ")
    old_set, new_set = list(dict.fromkeys(old_names)), list(dict.fromkeys(new_names))
    removed = [n for n in old_set if n not in new_set]
    added = [n for n in new_set if n not in old_set]
    if len(removed) == 1 and len(added) == 1:
        record_activity(
            issue, actor, field, removed[0], added[0], verb="updated", comment=f"changed {label} from {removed[0]} to {added[0]}"
        )
        return
    for name in removed:
        record_activity(issue, actor, field, name, "", verb="deleted", comment=f"removed {label} {name}")
    for name in added:
        record_activity(issue, actor, field, "", name, verb="created", comment=f"added {label} {name}")


def worklog_value(duration, started_at=None, description="", remaining=None):
    """Payload kept in old_value/new_value of a work log row; the web app reads it back."""
    return json.dumps(
        {
            "time": duration,
            "started_at": started_at.isoformat() if started_at else None,
            "description": description or "",
            "remaining": remaining,
        }
    )
