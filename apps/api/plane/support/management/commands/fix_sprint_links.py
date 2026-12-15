# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
Plane expects ONE active CycleIssue per work item. Keep the item's latest sprint (latest start date, then newest
link) active and soft-delete the other links, which stay as sprint history. Idempotent.

    python manage.py fix_sprint_links [--workspace ops] [--dry-run] [--backup /tmp/sprint-links.json]
"""

import json

from django.core.management.base import BaseCommand
from django.db.models import Count
from django.utils import timezone

from plane.db.models import CycleIssue


def fix(workspace_slug=None, dry_run=False):
    """Returns (items fixed, rows soft-deleted, backup rows)."""
    qs = CycleIssue.objects.all()
    if workspace_slug:
        qs = qs.filter(workspace__slug=workspace_slug)
    many = qs.values("issue_id").annotate(n=Count("id")).filter(n__gt=1).values_list("issue_id", flat=True)
    fixed, removed, backup = 0, 0, []
    for issue_id in list(many):
        links = list(CycleIssue.objects.filter(issue_id=issue_id).select_related("cycle"))
        links.sort(key=lambda link: (link.cycle.start_date is not None, link.cycle.start_date, link.created_at))
        extra = links[:-1]
        fixed += 1
        removed += len(extra)
        for link in extra:
            backup.append({"id": str(link.pk), "issue": str(issue_id), "cycle": str(link.cycle_id)})
        if not dry_run:
            CycleIssue._base_manager.filter(pk__in=[link.pk for link in extra]).update(deleted_at=timezone.now())
    return fixed, removed, backup


class Command(BaseCommand):
    help = "Keep one active sprint link per work item; earlier sprints become history"

    def add_arguments(self, parser):
        parser.add_argument("--workspace", default=None)
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--backup", default="/tmp/sprint-links-backup.json")

    def handle(self, *args, **opts):
        fixed, removed, backup = fix(opts["workspace"], opts["dry_run"])
        if backup and not opts["dry_run"]:
            with open(opts["backup"], "w") as fh:
                json.dump(backup, fh)
        self.stdout.write(f"{'Would fix' if opts['dry_run'] else 'Fixed'} {fixed} items, {removed} extra links")
