# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
Fold the legacy duplicate placeholder users (Atlassian "020-..." second accounts with the same name as a normal
account, e.g. Isaac Murillo x2, Baljot singh) into one person. Comments, assignments, history, @mentions,
subscriptions and memberships are re-pointed; the duplicate is deactivated (the importer maps its Jira account
to the kept person from then on). Idempotent. Writes a backup of every changed row.

    python manage.py merge_jira_people [--dry-run] [--backup /tmp/merge.json]
"""

from django.core.management.base import BaseCommand

from plane.support.jira_people import merge_duplicates


class Command(BaseCommand):
    help = "Merge legacy duplicate Jira placeholder users into one person"

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--backup", default="/tmp/merge-jira-people-backup.json")

    def handle(self, *args, **opts):
        report = merge_duplicates(dry_run=opts["dry_run"], backup_path=None if opts["dry_run"] else opts["backup"])
        for entry in report:
            self.stdout.write(
                f"{'would merge' if opts['dry_run'] else 'merged'} {entry['merge']} -> {entry['keep']} ({entry['name']}): {entry['rows']} rows"
            )
        if not report:
            self.stdout.write("Nothing to merge.")
