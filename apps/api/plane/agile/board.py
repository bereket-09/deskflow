# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Active sprints board: per project column layout and the one-query item feed."""

# Python imports
import uuid

# Django imports
from django.contrib.postgres.aggregates import ArrayAgg
from django.contrib.postgres.fields import ArrayField
from django.db.models import OuterRef, Subquery, UUIDField, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

# Third party imports
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

# Module imports
from plane.agile import services
from plane.agile.models import ACTIVE, CARD_FIELDS, ESTIMATIONS, SWIMLANES, BoardConfig
from plane.agile.views import MAX_ITEMS, BaseAgileView, _iso, _uuid, sprint_payload
from plane.db.models import Cycle, IssueActivity, IssueAssignee, ModuleIssue, ProjectMember, State
from plane.timetracking.models import IssueEstimate

ADMIN = 20
MAX_COLUMNS = 12
ALL_ACTIVE = "all-active"
GROUP_RANK = {"backlog": 0, "unstarted": 1, "started": 2, "completed": 3, "cancelled": 4}
EPIC_COLORS = (
    "#6366f1", "#0ea5e9", "#14b8a6", "#22c55e", "#eab308", "#f97316", "#ef4444", "#ec4899", "#a855f7", "#64748b",
)


def epic_color(value):
    """A stable colour per epic so a chip looks the same on every visit."""
    return EPIC_COLORS[uuid.UUID(str(value)).int % len(EPIC_COLORS)]


def project_states(project_id):
    """Board states in workflow order. Cancelled and triage states never get a column."""
    states = list(State.objects.filter(project_id=project_id, is_triage=False).order_by("sequence", "created_at"))
    states.sort(key=lambda s: GROUP_RANK.get(s.group, 9))
    return states


def state_payload(state):
    return {"id": str(state.id), "name": state.name, "group": state.group, "color": state.color}


REVIEW_WORDS = ("review", "test", "qa", "verif", "merge", "approval", "uat")
DEFAULT_COLUMNS = (("todo", "To Do"), ("in-progress", "In Progress"), ("review", "Review"), ("done", "Done"))


def default_column_key(state):
    if state.group in ("backlog", "unstarted"):
        return "todo"
    if state.group == "completed":
        return "done"
    name = state.name.lower()
    return "review" if any(w in name for w in REVIEW_WORDS) else "in-progress"


def default_columns(states):
    """Jira-style default: To Do / In Progress / Review / Done, built from state groups and names."""
    buckets = {key: [] for key, _ in DEFAULT_COLUMNS}
    for s in states:
        if s.group != "cancelled":
            buckets[default_column_key(s)].append(str(s.id))
    return [
        {"id": key, "name": name, "state_ids": buckets[key], "min": None, "max": None}
        for key, name in DEFAULT_COLUMNS
        if buckets[key]
    ]


def effective_config(project_id):
    """Stored config cleaned of deleted states, or the default board when none is stored."""
    states = project_states(project_id)
    known = {str(s.id) for s in states}
    row = BoardConfig.objects.filter(project_id=project_id).first()
    columns = None
    if row and row.columns:
        columns = []
        for col in row.columns:
            ids = [i for i in col.get("state_ids", []) if i in known]
            columns.append({**col, "state_ids": ids})
    return {
        "columns": columns if columns is not None else default_columns(states),
        "is_default": columns is None,
        "swimlane": row.swimlane if row else "none",
        "card_fields": row.card_fields if row else list(CARD_FIELDS),
        "estimation": row.estimation if row else "points",
        "states": [state_payload(s) for s in states],
    }


def _limit(raw, field):
    if raw in (None, ""):
        return None
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0 or raw > 9999:
        raise ValidationError({field: "Use a whole number between 0 and 9999, or leave it empty."})
    return raw


def clean_columns(raw, project_id):
    if not isinstance(raw, list) or not raw or len(raw) > MAX_COLUMNS:
        raise ValidationError({"columns": f"Add between 1 and {MAX_COLUMNS} columns."})
    valid = {str(s.id) for s in project_states(project_id)}
    seen_states, seen_ids, out = set(), set(), []
    for col in raw:
        if not isinstance(col, dict):
            raise ValidationError({"columns": "Each column must be an object."})
        name = str(col.get("name") or "").strip()[:60]
        if not name:
            raise ValidationError({"columns": "Every column needs a name."})
        col_id = str(col.get("id") or uuid.uuid4())[:64]
        if col_id in seen_ids:
            raise ValidationError({"columns": "Column ids must be unique."})
        seen_ids.add(col_id)
        state_ids = col.get("state_ids") or []
        if not isinstance(state_ids, list):
            raise ValidationError({"columns": "state_ids must be a list."})
        state_ids = [str(_uuid(i, "state_ids")) for i in state_ids]
        for sid in state_ids:
            if sid not in valid:
                raise ValidationError({"columns": "A state doesn't belong to this project."})
            if sid in seen_states:
                raise ValidationError({"columns": "A state can only be in one column."})
            seen_states.add(sid)
        low, high = _limit(col.get("min"), "min"), _limit(col.get("max"), "max")
        if low is not None and high is not None and low > high:
            raise ValidationError({"columns": f"The minimum of {name} is above its maximum."})
        out.append({"id": col_id, "name": name, "state_ids": list(dict.fromkeys(state_ids)), "min": low, "max": high})
    return out


class BoardConfigView(BaseAgileView):
    def get(self, request, slug, project_id):
        project = self.project_access(slug, project_id)
        return Response({**effective_config(project.id), "can_edit": self.is_admin(project)})

    def put(self, request, slug, project_id):
        project = self.project_access(slug, project_id)
        if not self.is_admin(project):
            raise NotFound()
        data = request.data
        row = BoardConfig.objects.filter(project=project).first()
        if row is None:
            row = BoardConfig(project=project, workspace=project.workspace)
        if "columns" in data:
            row.columns = clean_columns(data.get("columns"), project.id)
        if "swimlane" in data:
            if data.get("swimlane") not in SWIMLANES:
                raise ValidationError({"swimlane": f"Use one of {', '.join(SWIMLANES)}."})
            row.swimlane = data["swimlane"]
        if "estimation" in data:
            if data.get("estimation") not in ESTIMATIONS:
                raise ValidationError({"estimation": f"Use one of {', '.join(ESTIMATIONS)}."})
            row.estimation = data["estimation"]
        if "card_fields" in data:
            fields = data.get("card_fields")
            if not isinstance(fields, list) or any(f not in CARD_FIELDS for f in fields):
                raise ValidationError({"card_fields": f"Use any of {', '.join(CARD_FIELDS)}."})
            row.card_fields = list(dict.fromkeys(fields))
        row.save()
        return Response({**effective_config(project.id), "can_edit": True})

    def is_admin(self, project):
        return ProjectMember.objects.filter(
            project=project, member=self.request.user, is_active=True, role__gte=ADMIN
        ).exists()


class BoardView(BaseAgileView):
    def get(self, request, slug, project_id):
        project = self.project_access(slug, project_id)
        now = timezone.now()
        rows = services.open_cycles(project.id)
        active = [c for c, s in rows if s == ACTIVE]
        target = request.query_params.get("sprint") or ALL_ACTIVE
        if target == ALL_ACTIVE:
            shown = active
        else:
            target = _uuid(target, "sprint")
            shown = [c for c, _ in rows if c.id == target]
            if not shown:
                if not Cycle.objects.filter(pk=target, project=project).exists():
                    raise NotFound()
        shown_ids = [c.id for c in shown]
        stats = services.sprint_stats(project.id, [c.id for c in active])
        config = effective_config(project.id)
        return Response(
            {
                "sprints": [sprint_payload(c, stats) for c in active],
                "selected": [str(i) for i in shown_ids],
                **config,
                "items": self.items(project, shown_ids, now),
                "server_time": _iso(now),
            }
        )

    def items(self, project, cycle_ids, now):
        if not cycle_ids:
            return []
        assignees = (
            IssueAssignee.objects.filter(issue_id=OuterRef("pk"))
            .values("issue_id")
            .annotate(ids=ArrayAgg("assignee_id"))
            .values("ids")
        )
        last_move = (
            IssueActivity.objects.filter(issue_id=OuterRef("pk"), field="state")
            .order_by("-created_at")
            .values("created_at")[:1]
        )
        module = ModuleIssue.objects.filter(issue_id=OuterRef("pk"), module__deleted_at__isnull=True).order_by("created_at")
        minutes = IssueEstimate.objects.filter(issue_id=OuterRef("pk")).values("original_minutes")[:1]
        qs = (
            services.valid_issues(project.id)
            .filter(issue_cycle__cycle_id__in=cycle_ids, issue_cycle__deleted_at__isnull=True)
            .annotate(
                assignee_ids=Coalesce(Subquery(assignees), Value([], output_field=ArrayField(UUIDField()))),
                moved_at=Coalesce(Subquery(last_move), "updated_at"),
                module_id_=Subquery(module.values("module_id")[:1]),
                module_name=Subquery(module.values("module__name")[:1]),
                time_minutes=Subquery(minutes),
            )
            .order_by("sort_order", "sequence_id")
            .values(
                "id", "sequence_id", "name", "priority", "sort_order", "type_id", "parent_id", "updated_at",
                "estimate_point__value", "state_id", "state__name", "state__group", "state__color",
                "assignee_ids", "moved_at", "module_id_", "module_name", "time_minutes", "issue_cycle__cycle_id",
                "parent__sequence_id", "parent__name", "parent__type_id", "parent__type__is_epic",
                "parent__parent_id", "parent__parent__sequence_id", "parent__parent__name",
                "parent__parent__type__is_epic", "parent__parent__parent_id", "parent__parent__parent__sequence_id",
                "parent__parent__parent__name", "parent__parent__parent__type__is_epic",
            )[:MAX_ITEMS]
        )
        ident = project.identifier
        items, seen = [], set()
        for r in qs:
            if r["id"] in seen:
                continue
            seen.add(r["id"])
            epic = None
            for id_key, prefix in (
                ("parent_id", "parent__"),
                ("parent__parent_id", "parent__parent__"),
                ("parent__parent__parent_id", "parent__parent__parent__"),
            ):
                pid = r[id_key]
                if pid and r[prefix + "type__is_epic"]:
                    epic = {
                        "id": str(pid),
                        "key": f"{ident}-{r[prefix + 'sequence_id']}",
                        "name": r[prefix + "name"],
                        "color": epic_color(pid),
                    }
                    break
            if epic is None and r["module_id_"]:
                epic = {
                    "id": str(r["module_id_"]),
                    "key": None,
                    "name": r["module_name"],
                    "color": epic_color(r["module_id_"]),
                }
            parent = None
            if r["parent_id"]:
                parent = {
                    "id": str(r["parent_id"]),
                    "key": f"{ident}-{r['parent__sequence_id']}",
                    "name": r["parent__name"],
                    "type_id": str(r["parent__type_id"]) if r["parent__type_id"] else None,
                }
            items.append(
                {
                    "id": str(r["id"]),
                    "sequence_id": r["sequence_id"],
                    "project_identifier": ident,
                    "name": r["name"],
                    "state": {
                        "id": str(r["state_id"]) if r["state_id"] else None,
                        "name": r["state__name"],
                        "group": r["state__group"],
                        "color": r["state__color"],
                    },
                    "priority": r["priority"],
                    "assignee_ids": [str(a) for a in r["assignee_ids"]],
                    "type_id": str(r["type_id"]) if r["type_id"] else None,
                    "estimate_point": r["estimate_point__value"],
                    "time_minutes": r["time_minutes"],
                    "sort_order": r["sort_order"],
                    "sprint_id": str(r["issue_cycle__cycle_id"]),
                    "parent_id": str(r["parent_id"]) if r["parent_id"] else None,
                    "parent": parent,
                    "epic": epic,
                    "updated_at": _iso(r["updated_at"]),
                    "state_changed_at": _iso(r["moved_at"]),
                    "days_in_column": max((now - r["moved_at"]).days, 0),
                    "flagged": False,
                }
            )
        return items
