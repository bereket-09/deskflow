# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
Fill what an earlier Jira import left out, for items that are already in Plane. Idempotent, never overwrites a
value somebody changed, `--dry-run` only counts.

    python manage.py import_jira_backfill EXPORT_DIR --workspace ops [CTM DEVOPS ...] [--dry-run]

Per item: epic colour, resolution, environment, first response date, custom field values (Mirror, Recurring
Effort, ...), time in status (inactive custom field "Time in status"), watchers -> subscribers, and every sprint the
item was in (closed sprints become closed cycles). Per project: logo (picture), board configuration (columns from
board_config.json, only when the project has none) and the board's quick filters as project saved filters.
Needs board_config.json / logo.png from tools/jira-import/export_boards.py for the last two.
"""

import base64
import json
import os

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from plane.agile.models import BoardConfig
from plane.db.models import Issue, Project, State, Workspace
from plane.jql.models import SavedFilter
from plane.support.management.commands.import_jira import Importer, _dt, _load
from plane.workitems.jira import JiraFieldMapper

MIME = {"png": "image/png", "svg": "image/svg+xml"}


def logo_url(path):
    """data: URL for a small logo file (png or svg), or None."""
    if not os.path.isfile(path) or os.path.getsize(path) > 60_000:
        return None
    with open(path, "rb") as fh:
        data = fh.read()
    kind = "svg" if b"<svg" in data[:1000] else "png" if data[:4] == b"\x89PNG" else None
    return f"data:{MIME[kind]};base64,{base64.b64encode(data).decode()}" if kind else None


def board_columns(config, statuses, project):
    """Jira board columns -> BoardConfig columns (Jira status ids -> this project's states by name)."""
    names = {st["id"]: st["name"] for issue_type in statuses for st in issue_type.get("statuses", [])}
    by_name = {s.name: s for s in State.objects.filter(project=project, is_triage=False)}
    used, columns = set(), []
    for i, col in enumerate((config.get("columnConfig") or {}).get("columns", [])):
        ids = []
        for st in col.get("statuses", []):
            state = by_name.get(names.get(st["id"], ""))
            if state and state.pk not in used:
                used.add(state.pk)
                ids.append(str(state.pk))
        columns.append(
            {
                "id": f"jira-{i}",
                "name": (col.get("name") or f"Column {i + 1}")[:60],
                "state_ids": ids,
                "min": col.get("min"),
                "max": col.get("max"),
            }
        )
    return columns[:12]


class Command(BaseCommand):
    help = "Backfill epic colour, custom fields, sprint history, logos and board configuration of imported items"

    def add_arguments(self, parser):
        parser.add_argument("export_dir")
        parser.add_argument("keys", nargs="*")
        parser.add_argument("--workspace", required=True)
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **opts):
        ws = Workspace.objects.filter(slug=opts["workspace"]).first()
        if ws is None:
            raise CommandError(f"Workspace {opts['workspace']} not found")
        keys = [k.upper() for k in opts["keys"]] or sorted(
            p.external_id for p in Project.objects.filter(workspace=ws, external_source="jira")
        )
        importer = Importer(self, ws, opts["export_dir"], "", False, additive=True)
        for key in keys:
            with transaction.atomic():
                stats = self.project(importer, ws, key)
                if opts["dry_run"]:
                    transaction.set_rollback(True)
            if opts["dry_run"]:
                importer.users.clear()
            self.stdout.write(f"{key}: {stats}{' (dry run, nothing saved)' if opts['dry_run'] else ''}")

    def project(self, importer, ws, key):
        pdir = os.path.join(importer.export_dir, key)
        project = Project.objects.filter(workspace=ws, identifier=key, external_source="jira").first()
        if project is None:
            raise CommandError(f"{key} is not an imported Jira project")
        jira_project = _load(os.path.join(pdir, "project.json"))
        issues = _load(os.path.join(pdir, "issues.json"))
        if jira_project is None or issues is None:
            raise CommandError(f"No export found for {key} in {pdir}")
        names = _load(os.path.join(pdir, "fields.json"), {}) or {}
        statuses = _load(os.path.join(pdir, "statuses.json"), []) or []
        sprints = {sp["id"]: sp for sp in _load(os.path.join(pdir, "sprints.json"), []) or []}
        watchers = _load(os.path.join(pdir, "watchers.json"), {}) or {}
        sprint_field = {v: k for k, v in names.items()}.get("Sprint")
        mapper = JiraFieldMapper(project, jira_project, names, importer.user_for)
        mapper.status_names = {st["id"]: st["name"] for t in statuses for st in t.get("statuses", [])}

        cycles = {
            int(c.external_id): c
            for c in project.project_cycle.filter(external_source="jira")
            if (c.external_id or "").isdigit()
        }
        in_db = {i.external_id: i for i in Issue.objects.filter(project=project, external_source="jira")}
        stats = {"items": 0, "filled": 0, "new_cycles": 0, "sprint_links": 0}
        from plane.db.models import CycleIssue

        for raw in issues:
            issue = in_db.get(raw["key"])
            if issue is None:
                continue
            stats["items"] += 1
            if mapper.backfill(issue, raw):
                stats["filled"] += 1
            mapper.watchers(issue, watchers.get(raw["key"]))
            ids = []
            for sp in (raw["fields"].get(sprint_field) if sprint_field else None) or []:
                if not isinstance(sp, dict) or sp.get("id") not in sprints:
                    continue
                if sp["id"] not in cycles:
                    cycles[sp["id"]] = importer.make_cycle(project, sprints[sp["id"]], ws.owner)
                    stats["new_cycles"] += 1
                ids.append(sp["id"])
            before = CycleIssue._base_manager.filter(issue=issue).count()
            importer.link_sprints(issue, ids, cycles, project, _dt(raw["fields"].get("created")))
            stats["sprint_links"] += CycleIssue._base_manager.filter(issue=issue).count() - before

        # Logo: only when the project has none yet
        if not (project.logo_props or {}).get("in_use"):
            url = logo_url(os.path.join(pdir, "logo.png"))
            if url:
                Project.objects.filter(pk=project.pk).update(logo_props={"in_use": "image", "image": {"url": url}})
                stats["logo"] = True

        board = _load(os.path.join(pdir, "board_config.json"))
        if board:
            if not BoardConfig.objects.filter(project=project).exists():
                columns = board_columns(board.get("configuration") or {}, statuses, project)
                if columns:
                    estimation = ((board["configuration"].get("estimation") or {}).get("field") or {}).get(
                        "fieldId", ""
                    )
                    BoardConfig.objects.create(
                        project=project,
                        workspace=ws,
                        columns=columns,
                        estimation="time"
                        if "timeoriginalestimate" in estimation
                        else "points"
                        if estimation
                        else "count",
                    )
                    stats["board_columns"] = len(columns)
            for qf in board.get("quickfilters") or []:
                _, made = SavedFilter.objects.get_or_create(
                    project=project,
                    workspace=ws,
                    name=f"Quick filter: {qf['name']}"[:255],
                    defaults={
                        "owner": ws.owner,
                        "jql": qf.get("jql") or "",
                        "description": qf.get("description") or "",
                        "shared": SavedFilter.PROJECT,
                    },
                )
                stats["quick_filters"] = stats.get("quick_filters", 0) + int(made)
        return stats
