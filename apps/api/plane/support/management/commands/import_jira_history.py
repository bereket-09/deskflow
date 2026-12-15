# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
Load Jira change history (made by tools/jira-import/export_changelogs.py) into the History tab.

    python manage.py import_jira_history /path/to/export --workspace ops [--project CTM] [--dry-run]
    python manage.py import_jira_history --workspace ops --undo [--project CTM]

Every Jira change becomes an activity row dated when Jira recorded it, by the person who made it
(placeholder users, created when missing). Rows are written directly, so nothing is notified. Each row is
marked (JiraHistoryEntry), so a second run adds nothing and --undo removes exactly these rows.
"""

import json
import os
from collections import Counter

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.dateparse import parse_datetime

from plane.db.models import Workspace
from plane.support.jira_history import Lookup, import_histories, issues_by_key, states_by_name, undo
from plane.support.jira_people import PlaceholderUsers


class Command(BaseCommand):
    help = "Import Jira change history for imported work items into their History tab"

    def add_arguments(self, parser):
        parser.add_argument("export_dir", nargs="?", default="")
        parser.add_argument("--workspace", required=True)
        parser.add_argument("--project", default="", help="Only this project identifier (e.g. CTM)")
        parser.add_argument("--dry-run", action="store_true", help="Count what would be added, change nothing")
        parser.add_argument("--undo", action="store_true", help="Remove the history rows this command added")

    def handle(self, *args, **opts):
        ws = Workspace.objects.filter(slug=opts["workspace"]).first()
        if ws is None:
            raise CommandError(f"Workspace {opts['workspace']} not found")
        project = opts["project"].upper()
        if opts["undo"]:
            with transaction.atomic():
                self.stdout.write(f"Removed {undo(ws, project or None)} history rows")
            return
        if not opts["export_dir"]:
            raise CommandError("export_dir is required (unless --undo)")
        issues = issues_by_key(ws, project or None)
        people = PlaceholderUsers(ws)
        total, skipped, missing = 0, Counter(), 0
        for name in sorted(os.listdir(opts["export_dir"])):
            if project and name.upper() != project:
                continue
            histories = self._load(opts["export_dir"], name, "changelogs.json")
            if not histories:
                continue
            raw_issues = {i["key"]: i for i in self._load(opts["export_dir"], name, "issues.json") or []}
            lookup = Lookup(people)
            with transaction.atomic():
                for key, entries in histories.items():
                    issue = issues.get(key)
                    if issue is None:
                        missing += 1
                        continue
                    if not lookup.states:
                        lookup.states = states_by_name(issue.project)
                    fields = (raw_issues.get(key) or {}).get("fields", {})
                    reporter = people.for_person(fields.get("reporter") or fields.get("creator"))
                    count, skip = import_histories(
                        issue,
                        entries,
                        lookup,
                        created_by=reporter,
                        created_at=parse_datetime(fields.get("created") or ""),
                        dry_run=opts["dry_run"],
                    )
                    total += count
                    skipped.update(skip)
                if opts["dry_run"]:
                    transaction.set_rollback(True)
        verb = "would add" if opts["dry_run"] else "added"
        self.stdout.write(f"{verb} {total} history rows; {missing} Jira keys not in Plane")
        for field, count in skipped.most_common():
            self.stdout.write(f"  skipped (no Plane equivalent) {field}: {count}")

    @staticmethod
    def _load(root, project, filename):
        path = os.path.join(root, project, filename)
        if not os.path.exists(path):
            return None
        with open(path) as fh:
            return json.load(fh)
