# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
Replace Jira links and people in imported descriptions and comments with the editor's mention nodes.

    python manage.py rewrite_jira_links --workspace ops [--project CTM] [--dry-run] [--backup /path/backup.json]

  atlassian.net/browse/KEY-1 links and bare URLs  -> work item smart link (plain "KEY-1" if it does not exist here)
  Jira people (user-hover links)                  -> user mention of the placeholder user (plain name if unmapped)
  other links to the Jira site                    -> unlinked; attachment links point at our copy of the file

It writes HTML only (never through the API), so no notification is sent. It is safe to run again.
--backup dumps the rows it is about to change so they can be put back with --restore <file>.
"""

import base64
import json
from collections import Counter

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from plane.db.models import Issue, IssueComment, Workspace
from plane.support.jira_people import PlaceholderUsers
from plane.support.jira_links import LinkContext, convert_html, restore_people, write_html

SAMPLES = 3


class Command(BaseCommand):
    help = "Rewrite Jira links and people in imported work items and comments into mention nodes"

    def add_arguments(self, parser):
        parser.add_argument("--workspace", required=True, help="Workspace slug")
        parser.add_argument("--project", default="", help="Only this project identifier (e.g. CTM)")
        parser.add_argument("--prefix", default="", help="Prefix the import added to project identifiers")
        parser.add_argument("--dry-run", action="store_true", help="Count and show samples, change nothing")
        parser.add_argument("--backup", default="", help="Write the rows about to change to this JSON file first")
        parser.add_argument(
            "--restore-people",
            default="",
            help="Export dir: give plain names left by an earlier run their chip, using the accountIds in the export",
        )
        parser.add_argument("--restore", default="", help="Put back the rows from a --backup file and stop")

    def handle(self, *args, **opts):
        ws = Workspace.objects.filter(slug=opts["workspace"]).first()
        if ws is None:
            raise CommandError(f"Workspace {opts['workspace']} not found")
        if opts["restore"]:
            return self.restore(opts["restore"])

        ctx = LinkContext(ws, opts["prefix"].upper())
        if opts["restore_people"]:
            return self.restore_people(ws, ctx, opts)
        issues = Issue.issue_objects.filter(workspace=ws)
        comments = IssueComment.objects.filter(workspace=ws)
        if opts["project"]:
            issues = issues.filter(project__identifier=opts["project"].upper())
            comments = comments.filter(project__identifier=opts["project"].upper())

        changes = []  # (kind, obj, new_html)
        stats, other = Counter(), Counter()
        samples = []
        for issue in issues.only("id", "project_id", "description_html", "description_binary"):
            new, s, o = convert_html(issue.description_html, ctx, issue.project_id)
            stats.update(s)
            other.update(o)
            if new != issue.description_html:
                changes.append(("issue", issue, new))
        for comment in comments.only("id", "project_id", "comment_html"):
            new, s, o = convert_html(comment.comment_html, ctx, comment.project_id)
            stats.update(s)
            other.update(o)
            if new != comment.comment_html:
                changes.append(("comment", comment, new))

        for kind, obj, new in changes[:SAMPLES]:
            old = obj.description_html if kind == "issue" else obj.comment_html
            samples.append((kind, obj.id, old, new))

        n_issues = sum(1 for c in changes if c[0] == "issue")
        n_comments = len(changes) - n_issues
        verb = "would change" if opts["dry_run"] else "changed"
        self.stdout.write(
            f"{'DRY RUN: ' if opts['dry_run'] else ''}{n_issues} work items and {n_comments} comments {verb}"
        )
        for name, count in sorted(stats.items()):
            self.stdout.write(f"  {name}: {count}")
        for name, count in other.most_common():
            self.stdout.write(f"  jira link kind: {name}: {count}")
        if opts["dry_run"]:
            for kind, pk, old, new in samples:
                self.stdout.write(f"--- {kind} {pk} before\n{old[:700]}\n--- after\n{new[:700]}")
            return

        if opts["backup"]:
            rows = [
                {
                    "kind": kind,
                    "id": str(obj.id),
                    "html": obj.description_html if kind == "issue" else obj.comment_html,
                    "binary": base64.b64encode(bytes(obj.description_binary)).decode()
                    if kind == "issue" and obj.description_binary
                    else None,
                }
                for kind, obj, _ in changes
            ]
            with open(opts["backup"], "w") as fh:
                json.dump({"workspace": ws.slug, "rows": rows}, fh, ensure_ascii=False)
            self.stdout.write(f"Backup of {len(rows)} rows: {opts['backup']}")
        with transaction.atomic():
            for kind, obj, new in changes:
                write_html(kind, obj.id, new)

    def restore(self, path):
        with open(path) as fh:
            data = json.load(fh)
        with transaction.atomic():
            for row in data["rows"]:
                write_html(row["kind"], row["id"], row["html"], row.get("binary"))
        self.stdout.write(f"Restored {len(data['rows'])} rows from {path}")

    def restore_people(self, ws, ctx, opts):
        """Plain names -> chips, for people whose placeholder user only exists now (e.g. after import_jira_history)."""
        import os

        changed = 0
        comments = IssueComment.objects.filter(workspace=ws, external_source="jira")
        issues = Issue.issue_objects.filter(workspace=ws, external_source="jira")
        if opts["project"]:
            comments = comments.filter(project__identifier=opts["project"].upper())
            issues = issues.filter(project__identifier=opts["project"].upper())
        originals_c, originals_i = {}, {}
        for name in sorted(os.listdir(opts["restore_people"])):
            base = os.path.join(opts["restore_people"], name)
            if os.path.exists(os.path.join(base, "comments.json")):
                with open(os.path.join(base, "comments.json")) as fh:
                    for entries in json.load(fh).values():
                        originals_c.update({str(c["id"]): c.get("renderedBody") or "" for c in entries})
            if os.path.exists(os.path.join(base, "issues.json")):
                with open(os.path.join(base, "issues.json")) as fh:
                    for raw in json.load(fh):
                        originals_i[raw["key"]] = (raw.get("renderedFields") or {}).get("description") or ""
        people = None if opts["dry_run"] else PlaceholderUsers(ws, ctx.importer_users)
        todo = []
        for c in comments.only("id", "external_id", "comment_html"):
            new, n = restore_people(c.comment_html, originals_c.get(str(c.external_id), ""), ctx, people)
            if n:
                todo.append(("comment", c, new, n))
        for i in issues.only("id", "external_id", "description_html"):
            new, n = restore_people(i.description_html, originals_i.get(i.external_id, ""), ctx, people)
            if n:
                todo.append(("issue", i, new, n))
        self.stdout.write(
            f"{'DRY RUN: ' if opts['dry_run'] else ''}{sum(t[3] for t in todo)} names become chips in {len(todo)} rows"
        )
        if opts["dry_run"]:
            return
        with transaction.atomic():
            for kind, obj, new, _ in todo:
                write_html(kind, obj.id, new)
