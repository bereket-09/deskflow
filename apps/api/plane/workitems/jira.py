# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Jira → work item fields, used by the Jira importer: types, releases, components, resolution,
environment, reporter, story points and custom fields (Mirror, Recurring Effort, epic colour, ...)."""

import re
from datetime import datetime

from django.db.models import Q

from plane.db.models import Estimate, EstimatePoint, Issue, IssueSubscriber
from plane.workitems import types as wt
from plane.workitems.models import (
    Component,
    CustomField,
    CustomFieldValue,
    IssueComponent,
    IssueExtra,
    IssueRelease,
    Release,
)

SOURCE = "jira"
STORY_POINT_NAMES = ("Story Points", "Story point estimate")
FIRST_RESPONSE_NAMES = ("[CHART] Date of First Response",)
# Jira custom fields with a value we keep as project custom fields (others are system or computed)
SKIP_CUSTOM = {
    "Rank",
    "Sprint",
    "Epic Link",
    "Epic Name",
    "Epic Status",
    "Epic Colour",
    "Epic Color",
    "Issue color",
    "Development",
    "Start date",
    "Team",
    "Flagged",
    "Last Viewed",
    *STORY_POINT_NAMES,
    *FIRST_RESPONSE_NAMES,
}
SKIP_PREFIXES = ("[CHART]", "Checklist", "Time to ", "Σ", "Satisfaction", "Request ", "Approvals", "Organizations")
# Jira's ghx-label-N epic colours
GHX_COLORS = {
    "ghx-label-1": "#42526E",
    "ghx-label-2": "#FFC400",
    "ghx-label-3": "#FFE380",
    "ghx-label-4": "#4C9AFF",
    "ghx-label-5": "#00C7E6",
    "ghx-label-6": "#79F2C0",
    "ghx-label-7": "#C0B6F2",
    "ghx-label-8": "#998DD9",
    "ghx-label-9": "#FF7452",
    "ghx-label-10": "#B3D4FF",
    "ghx-label-11": "#79E2F2",
    "ghx-label-12": "#7A869A",
    "ghx-label-13": "#57D9A3",
    "ghx-label-14": "#FF8F73",
}
# Jira's named "Issue color" values
NAMED_COLORS = {
    "purple": "#8777D9",
    "dark_purple": "#5243AA",
    "blue": "#4C9AFF",
    "dark_blue": "#0052CC",
    "green": "#57D9A3",
    "dark_green": "#00875A",
    "teal": "#79E2F2",
    "dark_teal": "#00A3BF",
    "yellow": "#FFE380",
    "dark_yellow": "#FF991F",
    "orange": "#FF8F73",
    "dark_orange": "#DE350B",
    "grey": "#C1C7D0",
    "dark_grey": "#6B778C",
}


def jira_color(value):
    raw_color = str(value or "")
    return GHX_COLORS.get(raw_color) or NAMED_COLORS.get(raw_color) or (raw_color if raw_color.startswith("#") else "")


def _date(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value)[:10]).date()
    except ValueError:
        return None


def _dt(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00").replace("+0000", "+00:00"))
    except ValueError:
        return None


TIME_IN_STATUS = "[CHART] Time in Status"


def _span(ms):
    minutes = int(ms) // 60000
    days, rest = divmod(minutes, 1440)
    hours, mins = divmod(rest, 60)
    parts = [f"{days}d" if days else "", f"{hours}h" if hours else "", f"{mins}m" if mins and not days else ""]
    return " ".join(p for p in parts if p) or "0m"


def format_time_in_status(raw, status_names):
    """'10017_*:*_1_*:*_13927387508_*|*_10016_*:*_1_*:*_0' -> 'To Do 161d 3h · Done 0m'."""
    if not raw or not isinstance(raw, str):
        return ""
    out = []
    for chunk in raw.split("_*|*_"):
        bits = chunk.split("_*:*_")
        if len(bits) < 3 or not bits[2].isdigit():
            continue
        out.append(f"{status_names.get(bits[0], 'Status ' + bits[0])} {_span(bits[2])}")
    return " · ".join(out)


def _scalar(value):
    """Jira custom field value → plain string, or None."""
    if value is None or value == "" or value == [] or value == {}:
        return None
    if isinstance(value, dict):
        return value.get("value") or value.get("name") or value.get("displayName") or None
    if isinstance(value, list):
        parts = [p for p in (_scalar(v) for v in value) if p]
        return parts or None
    return value


class JiraFieldMapper:
    """Per project: creates releases, components, custom fields and story points, then fills each item."""

    def __init__(self, project, jira_project, names, user_for):
        self.project = project
        self.names = names  # {field id: display name}
        self.ids_by_name = {v: k for k, v in names.items()}
        self.user_for = user_for
        wt.ensure_project_types(project)
        self.types = {}
        self.releases = {}
        for v in jira_project.get("versions") or []:
            self.release(v)
        self.components = {}
        for c in jira_project.get("components") or []:
            self.component(c)
        self.fields = {}
        self.status_names = {}  # jira status id -> name (set by the importer)
        self.estimate = None
        self.points = {}

    # ---- project-level objects ------------------------------------------------------------
    def work_type(self, jira_type):
        name = (jira_type or {}).get("name") or wt.DEFAULT_TYPE_NAME
        if name.lower() in ("subtask", "sub-task", "sub task"):
            name = wt.SUBTASK_TYPE_NAME
        if name not in self.types:
            issue_type = wt.workspace_type(self.project.workspace, name)
            if (jira_type or {}).get("subtask") and issue_type.level != wt.SUBTASK_LEVEL:
                issue_type = wt.workspace_type(self.project.workspace, wt.SUBTASK_TYPE_NAME)
            wt.enable_type(self.project, issue_type)
            self.types[name] = issue_type
        return self.types[name]

    def release(self, v):
        name = (v.get("name") or "").strip()[:255]
        if not name:
            return None
        if name not in self.releases:
            status = (
                Release.ARCHIVED if v.get("archived") else Release.RELEASED if v.get("released") else Release.UNRELEASED
            )
            release = Release.objects.filter(project=self.project, name=name).first() or Release.objects.create(
                project=self.project,
                name=name,
                description=v.get("description") or "",
                start_date=_date(v.get("startDate")),
                release_date=_date(v.get("releaseDate")),
                status=status,
                released_at=_dt(v.get("releaseDate") + "T00:00:00+00:00")
                if v.get("released") and v.get("releaseDate")
                else None,
                external_source=SOURCE,
                external_id=str(v.get("id") or ""),
            )
            self.releases[name] = release
        return self.releases[name]

    def component(self, c):
        name = (c.get("name") or "").strip()[:255]
        if not name:
            return None
        if name not in self.components:
            lead = self.user_for(c.get("lead")) if c.get("lead") else None
            self.components[name] = Component.objects.filter(
                project=self.project, name=name
            ).first() or Component.objects.create(
                project=self.project,
                name=name,
                description=c.get("description") or "",
                lead=lead,
                external_source=SOURCE,
                external_id=str(c.get("id") or ""),
            )
        return self.components[name]

    def custom_field(self, field_id, sample):
        """Create a project custom field for a Jira custom field, guessing its type from the value."""
        if field_id in self.fields:
            return self.fields[field_id]
        name = self.names.get(field_id, field_id)
        if isinstance(sample, list):
            ftype = CustomField.MULTI
        elif isinstance(sample, dict) and ("value" in sample or "name" in sample):
            ftype = CustomField.SELECT
        elif isinstance(sample, (int, float)) and not isinstance(sample, bool):
            ftype = CustomField.NUMBER
        elif isinstance(sample, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", sample):
            ftype = CustomField.DATE
        elif isinstance(sample, str) and len(sample) > 255:
            ftype = CustomField.PARAGRAPH
        else:
            ftype = CustomField.TEXT
        field = CustomField.objects.filter(project=self.project, name=name[:255]).first() or CustomField.objects.create(
            project=self.project,
            name=name[:255],
            field_type=ftype,
            options=[],
            external_source=SOURCE,
            external_id=field_id,
        )
        self.fields[field_id] = field
        return field

    def _option(self, field, label):
        label = str(label).strip()[:100]
        for o in field.options:
            if o["label"] == label:
                return o["id"]
        oid = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")[:40] or f"o{len(field.options)}"
        if any(o["id"] == oid for o in field.options):
            oid = f"{oid}-{len(field.options)}"
        field.options = [*field.options, {"id": oid, "label": label, "color": ""}]
        CustomField.objects.filter(pk=field.pk).update(options=field.options)
        return oid

    def story_point(self, value):
        """Jira story points → the project's points estimate (created on first use)."""
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        label = f"{number:g}"
        if self.estimate is None:
            self.estimate = Estimate.objects.filter(
                project=self.project, type="points"
            ).first() or Estimate.objects.create(
                project=self.project, name="Story points", type="points", last_used=True, description="From Jira"
            )
            self.points = {p.value: p for p in EstimatePoint.objects.filter(estimate=self.estimate)}
            type(self.project).objects.filter(pk=self.project.pk).update(estimate=self.estimate)
        if label not in self.points:
            self.points[label] = EstimatePoint.objects.create(
                estimate=self.estimate, project=self.project, key=len(self.points), value=label
            )
        return self.points[label]

    # ---- per item ------------------------------------------------------------------------------
    def apply(self, issue, raw, reporter=None):
        f = raw["fields"]
        project = self.project
        updates = {"type": self.work_type(f.get("issuetype"))}

        for name in STORY_POINT_NAMES:
            fid = self.ids_by_name.get(name)
            if fid and f.get(fid) not in (None, ""):
                point = self.story_point(f[fid])
                if point:
                    updates["estimate_point"] = point
                    break
        Issue.objects.filter(pk=issue.pk).update(**updates)

        links = []
        for kind, key in ((IssueRelease.FIX, "fixVersions"), (IssueRelease.AFFECTS, "versions")):
            for v in f.get(key) or []:
                release = self.release(v)
                if release:
                    links.append(
                        IssueRelease(
                            issue=issue, version=release, kind=kind, project=project, workspace_id=project.workspace_id
                        )
                    )
        IssueRelease.objects.bulk_create(links, ignore_conflicts=True)
        IssueComponent.objects.bulk_create(
            [
                IssueComponent(issue=issue, component=comp, project=project, workspace_id=project.workspace_id)
                for comp in (self.component(c) for c in f.get("components") or [])
                if comp
            ],
            ignore_conflicts=True,
        )

        first_response = None
        for name in FIRST_RESPONSE_NAMES:
            fid = self.ids_by_name.get(name)
            if fid:
                first_response = _dt(f.get(fid))
        IssueExtra.objects.update_or_create(
            issue=issue,
            defaults={
                "project": project,
                "reporter": reporter,
                "resolution": ((f.get("resolution") or {}).get("name") or "")[:64],
                "resolved_at": _dt(f.get("resolutiondate")) if f.get("resolution") else None,
                "environment": f.get("environment") or "",
                "first_response_at": first_response,
            },
        )

        # Epic colour (Jira "Issue color" / ghx label) on the epic itself
        color_id = self.ids_by_name.get("Issue color") or self.ids_by_name.get("Epic Color")
        if color_id and f.get(color_id):
            color = jira_color(f[color_id])
            IssueExtra.objects.filter(issue=issue).update(color=color[:9])
        self.custom_values(issue, f)
        self.time_in_status(issue, f)

    def backfill(self, issue, raw):
        """Fill what an earlier import left empty (epic colour, resolution, environment, first response, custom
        field values, time in status). Never overwrites a value somebody has set since."""
        f = raw["fields"]
        extra = IssueExtra.objects.filter(issue=issue).first()
        if extra is None:
            extra = IssueExtra(issue=issue, project=self.project, workspace_id=self.project.workspace_id)
        wanted = {}
        if f.get("resolution"):
            wanted["resolution"] = ((f.get("resolution") or {}).get("name") or "")[:64]
            wanted["resolved_at"] = _dt(f.get("resolutiondate"))
        wanted["environment"] = f.get("environment") or ""
        for name in FIRST_RESPONSE_NAMES:
            fid = self.ids_by_name.get(name)
            if fid:
                wanted["first_response_at"] = _dt(f.get(fid))
        color_id = self.ids_by_name.get("Issue color") or self.ids_by_name.get("Epic Color")
        if color_id and f.get(color_id):
            wanted["color"] = jira_color(f[color_id])[:9]
        changed = False
        for column, value in wanted.items():
            if value and not getattr(extra, column):
                setattr(extra, column, value)
                changed = True
        if changed or extra._state.adding:
            extra.save()
        self.custom_values(issue, f)
        self.time_in_status(issue, f)
        return changed

    def custom_values(self, issue, f):
        """Custom field values (Mirror, Recurring Effort, ...). Existing values are kept (safe to re-run)."""
        project = self.project
        values = {}
        values_rows = []
        for fid, value in f.items():
            if not fid.startswith("customfield_"):
                continue
            name = self.names.get(fid, "")
            if not name or name in SKIP_CUSTOM or name.startswith(SKIP_PREFIXES):
                continue
            plain = _scalar(value)
            if plain is None or isinstance(value, dict) and "displayName" in value and "value" not in value:
                continue  # people pickers and empty values
            field = self.custom_field(fid, value)
            if field.field_type == CustomField.SELECT:
                stored = self._option(field, plain)
            elif field.field_type == CustomField.MULTI:
                stored = [self._option(field, p) for p in (plain if isinstance(plain, list) else [plain])]
            elif field.field_type == CustomField.NUMBER:
                try:
                    stored = float(plain)
                except (TypeError, ValueError):
                    continue
            else:
                stored = str(plain)
            values_rows.append(
                CustomFieldValue(
                    issue=issue, field=field, value=stored, project=project, workspace_id=project.workspace_id
                )
            )
        for name, value in values.items():
            field = CustomField.objects.filter(project=project, name=name).first() or CustomField.objects.create(
                project=project, name=name, field_type=CustomField.TEXT, external_source=SOURCE
            )
            values_rows.append(
                CustomFieldValue(
                    issue=issue, field=field, value=value, project=project, workspace_id=project.workspace_id
                )
            )
        CustomFieldValue.objects.bulk_create(values_rows, ignore_conflicts=True)

    def time_in_status(self, issue, f):
        """Jira's "[CHART] Time in Status" as readable text in an (inactive) custom field, kept for reports."""
        fid = self.ids_by_name.get(TIME_IN_STATUS)
        text = format_time_in_status(f.get(fid), self.status_names) if fid else ""
        if not text:
            return
        field = self.fields.get("time_in_status")
        if field is None:
            field = CustomField.objects.filter(project=self.project, name="Time in status").first()
            if field is None:
                field = CustomField.objects.create(
                    project=self.project,
                    name="Time in status",
                    description="Imported from Jira: time spent in each status",
                    field_type=CustomField.PARAGRAPH,
                    is_active=False,
                    external_source=SOURCE,
                    external_id=fid,
                )
            self.fields["time_in_status"] = field
        CustomFieldValue.objects.bulk_create(
            [
                CustomFieldValue(
                    issue=issue, field=field, value=text, project=self.project, workspace_id=self.project.workspace_id
                )
            ],
            ignore_conflicts=True,
        )

    def watchers(self, issue, people):
        IssueSubscriber.objects.bulk_create(
            [
                IssueSubscriber(issue=issue, subscriber=u, project=self.project, workspace=self.project.workspace)
                for u in (self.user_for(p) for p in people or [])
                if u
            ],
            ignore_conflicts=True,
        )


def jira_label_names():
    """Labels the old importer used as stand-ins; the real fields replace them."""
    return (
        Q(name__startswith="type: ")
        | Q(name__startswith="component: ")
        | Q(name__startswith="release: ")
        | Q(name__startswith="resolution: ")
    )
