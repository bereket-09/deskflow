# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
Load a Jira export (made by tools/jira-import/export_jira.py) into new Plane projects.

    python manage.py import_jira /path/to/export --workspace ops SUP DEVOPS CTM TAL [--replace] [--prefix J]

Each Jira project becomes its own Plane project with the same key and name (SUP-972 stays SUP-972), marked
external_source="jira", so the import never touches existing projects and can be removed with
--replace or by deleting the project. Mapping:

  status -> state (grouped by status category)     priority -> urgent/high/medium/low/none
  issue type -> work type, labels -> labels          sprint (latest) -> cycle
  fix/affects versions -> releases, components -> components, resolution, environment, reporter,
  story points -> estimate points, other custom fields (Mirror, Recurring Effort, ...) -> custom fields,
  watchers -> subscribers
  epic -> work item of type Epic                     epic link / sub-task / child -> parent
  issue links -> relations (blocks, duplicates, relates); other projects -> web link
  comments (with author and date), attachments. Nothing links back to Jira: the old key is kept only
  in external_id (and as the item number), because the team is leaving Jira, not syncing with it.

Jira people become local placeholder users (no password, no real email), so nothing is ever sent.
"""

# Python imports
import json
import mimetypes
import os
import re
from html import escape

# Django imports
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Max, Q
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

# Module imports
from plane.db.models import (
    Cycle,
    CycleIssue,
    FileAsset,
    Issue,
    IssueAssignee,
    IssueComment,
    IssueLabel,
    IssueRelation,
    IssueSequence,
    Label,
    Project,
    ProjectMember,
    ProjectUserProperty,
    State,
    Workspace,
)
from plane.db.models.issue import get_default_display_filters
from plane.settings.storage import S3Storage
from plane.support.jira_people import PLACEHOLDER_DOMAIN, PlaceholderUsers  # noqa: F401
from plane.support.jira_links import LinkContext, convert_html, write_html
from plane.support.services.tickets import sanitize_html
from plane.agile.models import SprintState
from plane.workitems.jira import JiraFieldMapper
from plane.timetracking.models import IssueEstimate, WorkLog
from plane.utils.path_validator import sanitize_filename

SOURCE = "jira"

PRIORITY_MAP = {
    "highest": "urgent",
    "blocker": "urgent",
    "critical": "urgent",
    "p1": "urgent",
    "urgent": "urgent",
    "high": "high",
    "major": "high",
    "p2": "high",
    "medium": "medium",
    "normal": "medium",
    "p3": "medium",
    "low": "low",
    "minor": "low",
    "p4": "low",
    "lowest": "low",
    "trivial": "low",
    "p5": "low",
}
CANCELLED_WORDS = ("cancel", "won't", "wont", "reject", "declin", "invalid", "duplicate", "not a bug", "abandon")
STATE_COLORS = {
    "backlog": "#a3a3a3",
    "unstarted": "#3f76ff",
    "started": "#f59e0b",
    "completed": "#16a34a",
    "cancelled": "#6b7280",
}
IMG_RE = re.compile(r'<img[^>]*?src="[^"]*/attachment/(?:content|thumbnail)/(\d+)[^"]*"[^>]*>', re.I)
LABEL_COLORS = ["#ef4444", "#f97316", "#eab308", "#22c55e", "#14b8a6", "#3b82f6", "#8b5cf6", "#ec4899", "#64748b"]


def _dt(value):
    return parse_datetime(value) if value else None


def _mins(seconds):
    if seconds is None:
        return None
    return max(int(round(int(seconds) / 60)), 0)


def _d(value):
    if not value:
        return None
    return parse_date(value[:10])


def _load(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path) as fh:
        return json.load(fh)


def _state_group(name, category):
    lowered = name.lower()
    if any(word in lowered for word in CANCELLED_WORDS):
        return "cancelled"
    if category == "done":
        return "completed"
    if category == "indeterminate":
        return "started"
    if "backlog" in lowered:
        return "backlog"
    return "unstarted"


def rewrite_jira_urls(workspace, prefix, users=None):
    """Turn Jira links and people in what was imported into mention nodes (see plane.support.jira_links)."""
    ctx = LinkContext(workspace, prefix, importer_users=users)
    changed = 0
    for issue in Issue.issue_objects.filter(workspace=workspace, external_source=SOURCE):
        html, _, _ = convert_html(issue.description_html, ctx, issue.project_id)
        if html != issue.description_html:
            write_html("issue", issue.pk, html)
            changed += 1
    for comment in IssueComment.objects.filter(workspace=workspace, external_source=SOURCE):
        html, _, _ = convert_html(comment.comment_html, ctx, comment.project_id)
        if html != comment.comment_html:
            write_html("comment", comment.pk, html)
            changed += 1
    return changed


def sprint_board_view(project):
    """Open the project grouped by sprint, the way a Jira backlog lists one section per sprint."""
    display = {
        **get_default_display_filters(),
        "group_by": "cycle",
        "order_by": "sort_order",
        "show_empty_groups": False,
    }
    for member_id in ProjectMember.objects.filter(project=project).values_list("member_id", flat=True):
        ProjectUserProperty.objects.update_or_create(
            project=project,
            user_id=member_id,
            workspace_id=project.workspace_id,
            defaults={"display_filters": display},
        )


class Importer:
    def __init__(
        self, cmd, workspace, export_dir, prefix, with_attachments, active_only=False, additive=False, missing_all=False
    ):
        self.active_only = active_only
        # with additive: add every item that is not in the project yet (not only the children of open epics)
        self.missing_all = missing_all
        # additive: the project was imported before; only add the children of its open epics (idempotent)
        self.additive = additive
        self.cmd = cmd
        self.ws = workspace
        self.export_dir = export_dir
        self.prefix = prefix
        self.with_attachments = with_attachments
        self.users = {}  # jira accountId -> User
        self.people = PlaceholderUsers(workspace, self.users)
        self.issues_by_key = {}  # jira key -> Issue (all projects in this run)
        self.pending_links = []  # (issue, raw issue) handled after every project exists
        self.site = None
        self.stats = {}
        self.stored = {}  # jira attachment id -> object-storage key (upload each file once)

    # ---- people ---------------------------------------------------------------------------
    def user_for(self, person):
        return self.people.for_person(person)

    # ---- one project ----------------------------------------------------------------------
    def import_project(self, key, replace, customer_board=False):
        pdir = os.path.join(self.export_dir, key)
        jira_project = _load(os.path.join(pdir, "project.json"))
        issues = _load(os.path.join(pdir, "issues.json"))
        if jira_project is None or issues is None:
            raise CommandError(f"No export found for {key} in {pdir}")
        names = _load(os.path.join(pdir, "fields.json"), {}) or {}
        sprints = _load(os.path.join(pdir, "sprints.json"), []) or []
        statuses = _load(os.path.join(pdir, "statuses.json"), []) or []
        # Rendered (HTML) comments, fetched separately; inline search comments are raw Jira markup
        rendered_comments = _load(os.path.join(pdir, "comments.json"), {}) or {}
        worklogs = _load(os.path.join(pdir, "worklogs.json"), {}) or {}
        logged = 0
        if issues and not self.site:
            self.site = issues[0]["self"].split("/rest/")[0]

        identifier = f"{self.prefix}{key}"[:12]
        existing = Project.objects.filter(workspace=self.ws, identifier=identifier).first()
        if existing:
            if existing.external_source != SOURCE:
                raise CommandError(f"Project {identifier} exists and is not a Jira import; pick another --prefix.")
            if not replace and not self.additive:
                raise CommandError(f"{identifier} was already imported. Use --replace to load it again.")
            if not self.additive:
                existing.delete(soft=False)
        if self.additive and not existing:
            raise CommandError(f"{identifier} has not been imported yet; --add-epic-children needs an earlier import.")

        owner = self.ws.owner
        project = (
            existing
            if self.additive
            else Project.objects.create(
                workspace=self.ws,
                identifier=identifier,
                name=jira_project["name"][:255],
                description=(
                    f"{'Customer board: external clients follow these tickets. ' if customer_board else 'Internal board. '}"
                    f"Read-only copy of Jira project {key}, imported for comparison."
                ),
                network=0,  # private: only the board's members see it (customers must never see other boards)
                # Sprints, epics and views are off by default in Plane; a Jira board needs them on
                cycle_view=True,
                module_view=True,
                issue_views_view=True,
                external_source=SOURCE,
                external_id=key,
                created_by=owner,
                project_lead=self.user_for(jira_project.get("lead")),
            )
        )
        if not self.additive:
            ProjectMember.objects.create(project=project, workspace=self.ws, member=owner, role=20)

        # States, in Jira's category order
        found = {}
        for issue_type in statuses:
            for status in issue_type.get("statuses", []):
                found.setdefault(status["name"], status.get("statusCategory", {}).get("key", "new"))
        for issue in issues:
            status = issue["fields"].get("status") or {}
            if status.get("name"):
                found.setdefault(status["name"], status.get("statusCategory", {}).get("key", "new"))
        order = {"backlog": 0, "unstarted": 1, "started": 2, "completed": 3, "cancelled": 4}
        states = {}
        if self.additive:
            states = {st.name: st for st in State.objects.filter(project=project)}
        ranked = sorted(found.items(), key=lambda kv: order[_state_group(*kv)])
        default_set = any(st.default for st in states.values())
        for i, (name, category) in enumerate(ranked):
            if name in states:
                continue
            group = _state_group(name, category)
            is_default = not default_set and group in ("backlog", "unstarted")
            default_set = default_set or is_default
            states[name] = State.objects.create(
                project=project,
                workspace=self.ws,
                name=name[:255],
                group=group,
                color=STATE_COLORS[group],
                default=is_default,
                sequence=(len(states) + i + 1) * 15000,
            )
        if not states:
            states["Open"] = State.objects.create(
                project=project,
                workspace=self.ws,
                name="Open",
                group="unstarted",
                color=STATE_COLORS["unstarted"],
                default=True,
            )

        # Field ids that differ per site
        field_id = {v: k for k, v in names.items()}
        sprint_field = field_id.get("Sprint")
        epic_link_field = field_id.get("Epic Link")
        start_field = field_id.get("Start date")
        rank_field = field_id.get("Rank")

        # Open sprints as in Jira's backlog: active ones, plus future ones planned on this project's boards
        boards = _load(os.path.join(pdir, "boards.json"), []) or []
        board_ids = {b.get("id") for b in boards}
        open_sprints = {
            sp["id"]
            for sp in sprints
            if sp.get("state") == "active" or (sp.get("state") == "future" and sp.get("originBoardId") in board_ids)
        }

        if self.additive and self.missing_all:
            have = set(
                Issue.all_objects.filter(project=project, external_source=SOURCE).values_list("external_id", flat=True)
            )
            issues = [raw for raw in issues if raw["key"] not in have]
        elif self.additive:
            issues = self.epic_children(issues, project, epic_link_field)
        elif self.active_only:
            # Only items in an open (active or future) sprint, plus their parents / epics so the hierarchy holds
            def active(raw):
                return any(
                    isinstance(sp, dict) and sp.get("id") in open_sprints
                    for sp in (raw["fields"].get(sprint_field) if sprint_field else None) or []
                )

            def open_epic(raw):
                f_ = raw["fields"]
                is_epic = (f_.get("issuetype") or {}).get("hierarchyLevel") == 1 or (f_.get("issuetype") or {}).get(
                    "name"
                ) == "Epic"
                return is_epic and ((f_.get("status") or {}).get("statusCategory") or {}).get("key") != "done"

            # Jira's backlog also lists every open epic in its epic panel
            keep = {raw["key"] for raw in issues if active(raw) or open_epic(raw)}
            by_key = {raw["key"]: raw for raw in issues}
            for key_ in list(keep):
                parent = (by_key[key_]["fields"].get("parent") or {}).get("key")
                while parent and parent in by_key and parent not in keep:
                    keep.add(parent)
                    parent = (by_key[parent]["fields"].get("parent") or {}).get("key")
            issues = [raw for raw in issues if raw["key"] in keep]
            sprints = [sp for sp in sprints if sp["id"] in open_sprints]

        # Cycles from sprints
        used = set()
        for raw in issues:
            for s in (raw["fields"].get(sprint_field) if sprint_field else None) or []:
                if isinstance(s, dict) and s.get("id"):
                    used.add(s["id"])
        used |= {
            sid
            for sid in open_sprints
            if any(sp["id"] == sid and sp.get("originBoardId") in board_ids for sp in sprints)
        }
        cycles = {}
        if self.additive:
            cycles = {
                int(c.external_id): c
                for c in Cycle.objects.filter(project=project, external_source=SOURCE)
                if (c.external_id or "").isdigit()
            }
        for sprint in sprints:
            if sprint["id"] not in used or sprint["id"] in cycles:
                continue
            cycles[sprint["id"]] = self.make_cycle(project, sprint, owner)

        # Jira fields as real features: types, releases, components, resolution, story points, custom fields
        mapper = JiraFieldMapper(project, jira_project, names, self.user_for)
        mapper.status_names = {st["id"]: st["name"] for issue_type in statuses for st in issue_type.get("statuses", [])}
        watchers = _load(os.path.join(pdir, "watchers.json"), {}) or {}
        labels = {}
        if self.additive:
            labels = {lab.name: lab for lab in Label.objects.filter(project=project)}

        def label(name, prefix=""):
            full = f"{prefix}{name}"[:255]
            if full not in labels:
                labels[full] = Label.objects.create(
                    project=project,
                    workspace=self.ws,
                    name=full,
                    color=LABEL_COLORS[len(labels) % len(LABEL_COLORS)],
                    external_source=SOURCE,
                )
            return labels[full]

        if self.additive and not self.issues_by_key:
            for existing_issue in Issue.objects.filter(workspace=self.ws, external_source=SOURCE):
                self.issues_by_key[existing_issue.external_id] = existing_issue

        # Pass 1: work items
        created = {}
        for raw in issues:
            f = raw["fields"]
            rendered = raw.get("renderedFields") or {}
            reporter = self.user_for(f.get("reporter")) or self.user_for(f.get("creator")) or owner
            priority = PRIORITY_MAP.get(((f.get("priority") or {}).get("name") or "").lower(), "none")
            status_name = (f.get("status") or {}).get("name")
            issue = Issue(
                project=project,
                workspace=self.ws,
                name=(f.get("summary") or raw["key"])[:255],
                description_html=sanitize_html(rendered.get("description")),
                priority=priority,
                state=states.get(status_name),
                start_date=_d(f.get(start_field)) if start_field else None,
                target_date=_d(f.get("duedate")),
                external_source=SOURCE,
                external_id=raw["key"],
                created_by=reporter,
            )
            issue.save()
            # Keep Jira's number, so SUP-972 becomes JSUP-972 (Plane continues from the highest one)
            number = raw["key"].rsplit("-", 1)[-1]
            if number.isdigit():
                issue.sequence_id = int(number)
                Issue.objects.filter(pk=issue.pk).update(sequence_id=issue.sequence_id)
                IssueSequence.objects.filter(issue=issue).update(sequence=issue.sequence_id)
            attachments_by_id = {str(a["id"]): a for a in f.get("attachment") or []}
            if IMG_RE.search(rendered.get("description") or ""):
                html = self.inline_images(rendered["description"], issue, attachments_by_id, pdir)
                Issue.objects.filter(pk=issue.pk).update(description_html=sanitize_html(html))
            Issue.objects.filter(pk=issue.pk).update(
                created_by=reporter,
                created_at=_dt(f.get("created")) or issue.created_at,
                updated_at=_dt(f.get("updated")) or issue.updated_at,
                completed_at=_dt(f.get("resolutiondate"))
                if issue.state and issue.state.group in ("completed", "cancelled")
                else None,
            )
            created[raw["key"]] = (issue, raw)
            self.issues_by_key[raw["key"]] = issue

            assignee = self.user_for(f.get("assignee"))
            if assignee:
                IssueAssignee.objects.create(issue=issue, assignee=assignee, project=project, workspace=self.ws)

            issue_labels = [label(name) for name in f.get("labels") or []]
            mapper.apply(issue, raw, reporter=reporter)
            mapper.watchers(issue, watchers.get(raw["key"]))
            for lab in {lab.id: lab for lab in issue_labels}.values():
                IssueLabel.objects.create(issue=issue, label=lab, project=project, workspace=self.ws)

            # Every sprint the item was in (the latest one is the newest row, so it is the item's current sprint)
            sprint_values = f.get(sprint_field) if sprint_field else None
            if sprint_values:
                ids = [s["id"] for s in sprint_values if isinstance(s, dict) and s.get("id") in cycles]
                self.link_sprints(issue, ids, cycles, project, _dt(f.get("created")))

            comments = rendered_comments.get(raw["key"], raw.get("_comments") or [])
            raw["_comments"] = comments
            for c in comments:
                author = self.user_for(c.get("author")) or owner
                body = c.get("renderedBody") or c.get("body")
                comment = IssueComment(
                    issue=issue,
                    project=project,
                    workspace=self.ws,
                    actor=author,
                    created_by=author,
                    comment_html=sanitize_html(body),
                    access="INTERNAL",
                    external_source=SOURCE,
                    external_id=str(c.get("id")),
                )
                comment.save()
                if IMG_RE.search(body or ""):
                    comment.comment_html = sanitize_html(
                        self.inline_images(body, issue, attachments_by_id, pdir, comment=comment)
                    )
                    comment.save()
                IssueComment.objects.filter(pk=comment.pk).update(
                    created_by=author,
                    created_at=_dt(c.get("created")) or comment.created_at,
                    updated_at=_dt(c.get("updated")) or comment.updated_at,
                )

            # Time tracking: estimates and every work log entry (Jira keeps real durations; no 36h cap here)
            tt = f.get("timetracking") or {}
            if tt.get("originalEstimateSeconds") is not None or tt.get("remainingEstimateSeconds") is not None:
                IssueEstimate.objects.create(
                    issue=issue,
                    project=project,
                    workspace=self.ws,
                    original_minutes=_mins(tt.get("originalEstimateSeconds")),
                    remaining_minutes=_mins(tt.get("remainingEstimateSeconds")),
                )
            entries = []
            for w in worklogs.get(raw["key"], (f.get("worklog") or {}).get("worklogs") or []):
                minutes = _mins(w.get("timeSpentSeconds"))
                if not minutes:
                    continue
                author = self.user_for(w.get("author")) or owner
                entries.append(
                    WorkLog(
                        issue=issue,
                        project=project,
                        workspace=self.ws,
                        user=author,
                        created_by=author,
                        started_at=_dt(w.get("started")) or issue.created_at,
                        minutes=minutes,
                        description=(w.get("comment") if isinstance(w.get("comment"), str) else "") or "",
                        billable=True,
                        external_source=SOURCE,
                        external_id=str(w.get("id")),
                    )
                )
            WorkLog.objects.bulk_create(entries)
            logged += len(entries)

            if self.with_attachments:
                self.attach(issue, f.get("attachment") or [], pdir)

        # Jira's rank (LexoRank strings sort as text) becomes Plane's manual order
        if rank_field:
            ranked = sorted(created.values(), key=lambda item: item[1]["fields"].get(rank_field) or "~")
            base = 0
            if self.additive:
                base = max(
                    Issue.objects.filter(project=project)
                    .exclude(pk__in=[i.pk for i, _ in created.values()])
                    .aggregate(m=Max("sort_order"))["m"]
                    or 0,
                    0,
                )
            for position, (issue, _) in enumerate(ranked):
                Issue.objects.filter(pk=issue.pk).update(sort_order=base + (position + 1) * 1000)

        # Pass 2: parents. Epics are real work items (type Epic); their children point at them as parent,
        # which is Jira's "Epic Link" / parent field.
        modules = {}
        for key_, (issue, raw) in created.items():
            f = raw["fields"]
            parent_key = (f.get("parent") or {}).get("key") or (f.get(epic_link_field) if epic_link_field else None)
            if not isinstance(parent_key, str):
                continue
            parent = self.issues_by_key.get(parent_key) if self.additive else created.get(parent_key, (None,))[0]
            if parent is not None and parent.pk != issue.pk:
                Issue.objects.filter(pk=issue.pk).update(parent=parent)
        self.pending_links.extend(created.values())

        # Everyone assigned, reporting or commenting becomes a project member (needed for pickers and filters)
        people = set(IssueAssignee.objects.filter(project=project).values_list("assignee_id", flat=True))
        people |= set(Issue.objects.filter(project=project).values_list("created_by_id", flat=True))
        people |= set(IssueComment.objects.filter(project=project).values_list("actor_id", flat=True))
        people |= set(WorkLog.objects.filter(project=project).values_list("user_id", flat=True))
        people.discard(None)
        people.discard(owner.id)
        ProjectMember.objects.bulk_create(
            [ProjectMember(project=project, workspace=self.ws, member_id=uid, role=15) for uid in people],
            ignore_conflicts=True,
        )
        if not self.additive:
            sprint_board_view(project)

        self.stats[key] = {
            "project": identifier,
            "issues": len(created),
            "states": len(states),
            "cycles": len(cycles),
            "modules": len(modules),
            "labels": len(labels),
            "comments": sum(len(raw.get("_comments") or []) for _, raw in created.values()),
            "work_logs": logged,
        }
        return project

    def make_cycle(self, project, sprint, owner):
        cycle = Cycle.objects.create(
            project=project,
            workspace=self.ws,
            name=sprint.get("name", "Sprint")[:255],
            description=sprint.get("goal") or "",
            start_date=_dt(sprint.get("startDate")),
            end_date=_dt(sprint.get("completeDate") or sprint.get("endDate")),
            owned_by=owner,
            external_source=SOURCE,
            external_id=str(sprint["id"]),
        )
        # Jira's own sprint state wins over dates (active sprints often run past their end date)
        SprintState.objects.create(
            cycle=cycle,
            project=project,
            status={"active": "active", "future": "planned", "closed": "closed"}.get(sprint.get("state"), "planned"),
            goal=sprint.get("goal") or "",
            started_at=_dt(sprint.get("activatedDate") or sprint.get("startDate"))
            if sprint.get("state") != "future"
            else None,
            completed_at=_dt(sprint.get("completeDate")) if sprint.get("state") == "closed" else None,
        )
        return cycle

    def link_sprints(self, issue, ids, cycles, project, item_created):
        """Sprint history: the last sprint is the item's one active CycleIssue (Plane expects one); earlier sprints
        are kept as soft-deleted rows. Skips sprints the item already has a row for (active or not)."""
        have = set(CycleIssue._base_manager.filter(issue=issue).values_list("cycle_id", flat=True))
        active = CycleIssue.objects.filter(issue=issue).exists()
        for position, sid in enumerate(ids):
            cycle = cycles[sid]
            if cycle.pk in have:
                continue
            is_latest = position == len(ids) - 1
            if is_latest and active:
                continue  # it already has a current sprint (set by an earlier run or by a person)
            link = CycleIssue.objects.create(cycle=cycle, issue=issue, project=project, workspace=self.ws)
            have.add(cycle.pk)
            # In the sprint since it started, or since the item was created (reports read this date)
            joined = (
                max(d for d in (cycle.start_date, item_created) if d) if (cycle.start_date or item_created) else None
            )
            changes = {"deleted_at": timezone.now()} if not is_latest else {}
            if joined:
                changes["created_at"] = joined
            if changes:
                CycleIssue._base_manager.filter(pk=link.pk).update(**changes)

    def epic_children(self, issues, project, epic_link_field):
        """Items below an open epic (children and their sub-tasks) that are not in the project yet."""
        by_key = {raw["key"]: raw for raw in issues}

        def parent_of(raw):
            f_ = raw["fields"]
            value = (f_.get("parent") or {}).get("key") or (f_.get(epic_link_field) if epic_link_field else None)
            return value if isinstance(value, str) else None

        def is_open_epic(raw):
            f_ = raw["fields"]
            kind = f_.get("issuetype") or {}
            is_epic = kind.get("hierarchyLevel") == 1 or kind.get("name") == "Epic"
            return is_epic and ((f_.get("status") or {}).get("statusCategory") or {}).get("key") != "done"

        wanted = {k for k, raw in by_key.items() if is_open_epic(raw)}
        grew = True
        while grew:
            grew = False
            for k, raw in by_key.items():
                if k not in wanted and parent_of(raw) in wanted:
                    wanted.add(k)
                    grew = True
        have = set(
            Issue.objects.filter(project=project, external_source=SOURCE, external_id__in=wanted).values_list(
                "external_id", flat=True
            )
        )
        return [raw for raw in issues if raw["key"] in wanted and raw["key"] not in have]

    # ---- attachments ------------------------------------------------------------------------
    def upload(self, att, pdir):
        """Upload one exported Jira attachment (once). Returns (key, name, content_type, size) or None."""
        path = os.path.join(pdir, "attachments", f"{att['id']}_{att['filename'].replace('/', '_')}")
        if not os.path.isfile(path):
            return None
        name = sanitize_filename(att["filename"]) or f"attachment-{att['id']}"
        content_type = att.get("mimeType") or mimetypes.guess_type(name)[0] or "application/octet-stream"
        size = os.path.getsize(path)
        key = self.stored.get(str(att["id"]))
        if key is None:
            key = f"{self.ws.id}/jira-{att['id']}-{name}"
            with open(path, "rb") as fh:
                if not S3Storage().upload_file(fh, key, content_type=content_type):
                    return None
            self.stored[str(att["id"])] = key
        return key, name, content_type, size

    def inline_images(self, html, issue, attachments_by_id, pdir, comment=None):
        """Swap Jira-hosted <img> tags for Plane image components backed by our own storage."""

        def swap(match):
            att = attachments_by_id.get(match.group(1))
            stored = self.upload(att, pdir) if att and self.with_attachments else None
            if stored is None:
                label = escape(att["filename"]) if att else "image"
                return f"<em>[{label}: not imported]</em>"
            key, name, content_type, size = stored
            asset = FileAsset.objects.create(
                attributes={"name": name, "type": content_type, "size": size},
                asset=key,
                size=size,
                workspace_id=self.ws.id,
                project_id=issue.project_id,
                issue_id=issue.id,
                comment=comment,
                entity_identifier=str(comment.id if comment else issue.id),
                entity_type=(
                    FileAsset.EntityTypeContext.COMMENT_DESCRIPTION
                    if comment
                    else FileAsset.EntityTypeContext.ISSUE_DESCRIPTION
                ),
                is_uploaded=True,
                external_source=SOURCE,
                external_id=str(att["id"]),
            )
            return f'<image-component src="{asset.id}"></image-component>'

        return IMG_RE.sub(swap, html)

    def attach(self, issue, attachments, pdir):
        left_in_jira = []
        for att in attachments:
            stored = self.upload(att, pdir)
            if stored is None:
                left_in_jira.append(att.get("filename") or f"attachment {att.get('id')}")
                continue
            key, name, content_type, size = stored
            author = self.user_for(att.get("author"))
            asset = FileAsset.objects.create(
                attributes={"name": name, "type": content_type, "size": size},
                asset=key,
                size=size,
                workspace_id=self.ws.id,
                project_id=issue.project_id,
                issue_id=issue.id,
                created_by=author,
                entity_type=FileAsset.EntityTypeContext.ISSUE_ATTACHMENT,
                is_uploaded=True,
                external_source=SOURCE,
                external_id=str(att["id"]),
            )
            FileAsset.objects.filter(pk=asset.pk).update(
                created_by=author, created_at=_dt(att.get("created")) or asset.created_at
            )
        if left_in_jira:
            # Older items: the files move with the full migration later; until then the item says what it had.
            names = ", ".join(escape(n) for n in left_in_jira)
            note = f"<p><em>Attachments kept in Jira until the file migration: {names}</em></p>"
            html = Issue.objects.filter(pk=issue.pk).values_list("description_html", flat=True).first() or ""
            Issue.objects.filter(pk=issue.pk).update(description_html=sanitize_html(html + note))

    # ---- links across every imported project --------------------------------------------
    def imported(self, key):
        """An item brought over in an earlier run (boards are imported one at a time)."""
        return Issue.issue_objects.filter(workspace=self.ws, external_source=SOURCE, external_id=key).first()

    def relink(self, key):
        """Queue the Jira links of an already imported project, so link_all can add the ones still missing."""
        issues = _load(os.path.join(self.export_dir, key, "issues.json")) or []
        for raw in issues:
            if raw["fields"].get("issuelinks"):
                issue = self.imported(raw["key"])
                if issue is not None:
                    self.pending_links.append((issue, raw))

    def link_all(self):
        seen = set()
        for issue, raw in self.pending_links:
            if raw["key"] in seen:
                continue
            seen.add(raw["key"])
            for link in raw["fields"].get("issuelinks") or []:
                other_raw = link.get("outwardIssue")
                if not other_raw:
                    continue  # each link is listed on both ends; handle it once, from the outward side
                kind = (link.get("type") or {}).get("name", "").lower()
                other = self.issues_by_key.get(other_raw["key"]) or self.imported(other_raw["key"])
                if other is None:
                    continue  # target project was not migrated; no links back to Jira
                if kind.startswith("block"):
                    rel = dict(issue=other, related_issue=issue, relation_type="blocked_by")
                elif kind.startswith("duplicat"):
                    rel = dict(issue=issue, related_issue=other, relation_type="duplicate")
                else:
                    rel = dict(issue=issue, related_issue=other, relation_type="relates_to")
                # Plane keeps one relation per pair of items; Jira can hold several link types per pair.
                pair = IssueRelation.objects.filter(
                    Q(issue=rel["issue"], related_issue=rel["related_issue"])
                    | Q(issue=rel["related_issue"], related_issue=rel["issue"])
                )
                if rel["issue"].pk != rel["related_issue"].pk and not pair.exists():
                    IssueRelation.objects.create(project_id=rel["issue"].project_id, workspace=self.ws, **rel)


class Command(BaseCommand):
    help = "Import a Jira export (tools/jira-import/export_jira.py) into new, separate Plane projects"

    def add_arguments(self, parser):
        parser.add_argument("export_dir")
        parser.add_argument("keys", nargs="+")
        parser.add_argument("--workspace", required=True, help="Workspace slug to import into")
        parser.add_argument(
            "--prefix", default="", help="Optional prefix for project identifiers (default: keep the Jira key)"
        )
        parser.add_argument("--replace", action="store_true", help="Delete an earlier import of the same project first")
        parser.add_argument("--no-attachments", action="store_true")
        parser.add_argument(
            "--active-sprints-only",
            action="store_true",
            help="Only items in currently active sprints (plus their parents)",
        )
        parser.add_argument(
            "--add-epic-children",
            action="store_true",
            help="Projects were imported earlier: add the children (and their sub-tasks) of open epics that are missing. "
            "Idempotent; combine with --dry-run to only count",
        )
        parser.add_argument(
            "--dry-run", action="store_true", help="With --add-epic-children: count what would be added, change nothing"
        )
        parser.add_argument(
            "--add-missing",
            action="store_true",
            help="Project was imported before: add every item that is missing (full history). Existing items are "
            "left as they are. Idempotent",
        )
        parser.add_argument(
            "--relink", action="store_true", help="Only add links between items of boards imported in separate runs"
        )
        parser.add_argument("--customer-boards", default="", help="Comma-separated Jira keys that clients can see")

    def handle(self, *args, **opts):
        ws = Workspace.objects.filter(slug=opts["workspace"]).first()
        if ws is None:
            raise CommandError(f"Workspace {opts['workspace']} not found")
        importer = Importer(
            self,
            ws,
            opts["export_dir"],
            opts["prefix"].upper(),
            not opts["no_attachments"],
            active_only=opts["active_sprints_only"],
            additive=opts["add_epic_children"] or opts["add_missing"],
            missing_all=opts["add_missing"],
        )
        if opts["relink"]:
            for key in opts["keys"]:
                importer.relink(key.upper())
            with transaction.atomic():
                importer.link_all()
            self.stdout.write(self.style.SUCCESS("Links between imported boards are up to date."))
            return
        if opts["add_epic_children"] and opts["dry_run"]:
            importer.with_attachments = False
        for key in opts["keys"]:
            with transaction.atomic():
                customer = key.upper() in {k.strip().upper() for k in opts["customer_boards"].split(",") if k.strip()}
                importer.import_project(key.upper(), opts["replace"], customer_board=customer)
                if opts["dry_run"]:
                    transaction.set_rollback(True)
            if opts["dry_run"]:
                importer.users.clear()  # the placeholder users made in the rolled-back run are gone
                importer.issues_by_key.clear()
            self.stdout.write(f"{key}: {importer.stats[key.upper()]}")
        if opts["dry_run"]:
            self.stdout.write(self.style.WARNING("Dry run: nothing was saved."))
            return
        with transaction.atomic():
            importer.link_all()
            rewritten = rewrite_jira_urls(ws, opts["prefix"].upper(), importer.users)
        self.stdout.write(f"Turned Jira links and people into mentions in {rewritten} descriptions and comments.")
        self.stdout.write(self.style.SUCCESS(f"Done. {len(importer.users)} Jira people mapped to placeholder users."))
