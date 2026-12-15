# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Sort imported people into staff and customers; customers become Guests on their own board only.

python manage.py classify_people --evidence access-evidence.json --report report.md          (dry run)
python manage.py classify_people --evidence access-evidence.json --report report.md --apply --backup undo.json
python manage.py classify_people --restore undo.json                                           (undo)
"""

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from plane.access import classification as c
from plane.db.models import Workspace


class Command(BaseCommand):
    help = "Classify imported people as staff or customers and apply guest access for the confident customers."

    def add_arguments(self, parser):
        parser.add_argument("--workspace", default="ops")
        parser.add_argument("--evidence", help="JSON written by tools/jira-import/people_evidence.py")
        parser.add_argument("--report", help="Write the review file (markdown) here")
        parser.add_argument("--apply", action="store_true", help="Change roles and memberships (default: dry run)")
        parser.add_argument("--backup", help="Where to save the undo file (required with --apply)")
        parser.add_argument("--restore", help="Undo a previous --apply from its backup file")
        parser.add_argument("--internal", default=",".join(c.INTERNAL_BOARDS), help="Internal board identifiers")
        parser.add_argument("--customer-boards", default=",".join(c.CUSTOMER_BOARDS))

    def handle(self, *args, **o):
        workspace = Workspace.objects.filter(slug=o["workspace"]).first()
        if workspace is None:
            raise CommandError("Unknown workspace")
        if o["restore"]:
            c.restore(workspace, Path(o["restore"]).read_text())
            self.stdout.write("Restored.")
            return
        if not o["evidence"]:
            raise CommandError("--evidence is required")
        evidence = json.loads(Path(o["evidence"]).read_text())
        internal = tuple(x for x in o["internal"].split(",") if x)
        verdicts = c.classify_all(evidence, internal=internal)
        c.mark_cross_customer(workspace, verdicts)
        if o["apply"]:
            if not o["backup"]:
                raise CommandError("--apply needs --backup <file> so it can be undone")
            users = [v.user for v in verdicts if v.user is not None]
            Path(o["backup"]).write_text(c.backup(workspace, users))
            changed = c.apply(workspace, verdicts, tuple(x for x in o["customer_boards"].split(",") if x))
            for k, n in changed.items():
                self.stdout.write(f"{k}: {n}")
        if o["report"]:
            Path(o["report"]).write_text(c.render_report(verdicts, applied=o["apply"]))
            self.stdout.write(f"Report: {o['report']}")
        for role in ("customer", "staff", "unsure"):
            self.stdout.write(f"{role}: {sum(1 for v in verdicts if v.role == role)}")
