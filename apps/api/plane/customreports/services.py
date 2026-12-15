# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Run a saved report config: pick items with JQL, group them for a chart, or list them as a table with
computed (formula) columns."""

import re
from collections import defaultdict

from django.db.models import Sum
from rest_framework.exceptions import ValidationError

from plane.customreports import formula as fm
from plane.db.models import Issue, IssueAssignee, IssueLabel, ProjectMember
from plane.jql.compiler import MEMBER_ROLE, compile_jql
from plane.timetracking.models import WorkLog
from plane.workitems.models import CustomField, CustomFieldValue

MAX_ITEMS = 5000
MAX_TABLE_ROWS = 500
MAX_FORMULAS = 10
CHARTS = ("bar", "pie", "line", "table")
METRICS = ("count", "sum_estimate", "sum_time_hours")
GROUPS = ("state", "state_group", "priority", "assignee", "label", "type", "project", "created_month", "due_month", "resolved_month")
COLUMNS = ("key", "name", "type", "state", "state_group", "priority", "assignees", "labels", "project", "reporter",
           "created_at", "updated_at", "start_date", "due_date", "completed_at", "estimate", "time_spent_hours", "parent")
COLUMN_LABELS = {
    "key": "Key", "name": "Summary", "type": "Type", "state": "Status", "state_group": "Status category",
    "priority": "Priority", "assignees": "Assignees", "labels": "Labels", "project": "Project", "reporter": "Reporter",
    "created_at": "Created", "updated_at": "Updated", "start_date": "Start date", "due_date": "Due date",
    "completed_at": "Resolved", "estimate": "Estimate", "time_spent_hours": "Time spent (h)", "parent": "Parent",
}


def clean_config(config, project=None):
    if not isinstance(config, dict):
        raise ValidationError({"config": "Must be an object."})
    kind = config.get("kind", "chart")
    if kind not in ("chart", "table"):
        raise ValidationError({"config": "kind must be chart or table."})
    out = {"kind": kind, "jql": str(config.get("jql") or "").strip()[:4000]}
    if kind == "chart":
        group = config.get("group_by", "state")
        if group not in GROUPS and not str(group).startswith("custom:"):
            raise ValidationError({"group_by": "Unknown grouping."})
        if config.get("metric", "count") not in METRICS:
            raise ValidationError({"metric": "Unknown metric."})
        if config.get("chart", "bar") not in CHARTS:
            raise ValidationError({"chart": "Unknown chart type."})
        out.update(group_by=group, metric=config.get("metric", "count"), chart=config.get("chart", "bar"))
        return out
    columns = config.get("columns") or ["key", "name", "state", "priority", "assignees"]
    if not isinstance(columns, list) or len(columns) > 30:
        raise ValidationError({"columns": "Pick up to 30 columns."})
    for c in columns:
        if c not in COLUMNS and not str(c).startswith("custom:"):
            raise ValidationError({"columns": f"Unknown column {c}."})
    formulas = config.get("formulas") or []
    if not isinstance(formulas, list) or len(formulas) > MAX_FORMULAS:
        raise ValidationError({"formulas": f"At most {MAX_FORMULAS} computed columns."})
    cleaned = []
    for f in formulas:
        name = str((f or {}).get("name") or "").strip()[:60]
        text = str((f or {}).get("formula") or "").strip()
        if not name:
            raise ValidationError({"formulas": "Each computed column needs a name."})
        try:
            fm.validate(text)
        except fm.FormulaError as exc:
            raise ValidationError({"formulas": f"{name}: {exc}"})
        cleaned.append({"name": name, "formula": text})
    sort = str(config.get("sort") or "")
    try:
        limit = min(int(config.get("limit") or 200), MAX_TABLE_ROWS)
    except (TypeError, ValueError):
        raise ValidationError({"limit": "Must be a number."})
    out.update(columns=columns, formulas=cleaned, sort=sort, limit=max(limit, 1), desc=bool(config.get("desc")))
    return out


def _visible_projects(workspace, user, project):
    if project is not None:
        return [project.id]
    return list(
        ProjectMember.objects.filter(
            workspace=workspace, member=user, is_active=True, role__gte=MEMBER_ROLE,
            project__archived_at__isnull=True, project__deleted_at__isnull=True,
        ).values_list("project_id", flat=True)
    )


def select_issues(config, workspace, user, project):
    visible = _visible_projects(workspace, user, project)
    jql = config.get("jql")
    if jql:
        try:
            qs = compile_jql(jql, workspace, user, visible_project_ids=visible).queryset
        except Exception as exc:
            raise ValidationError({"jql": f"Invalid JQL: {str(exc)[:200]}"})
        if project is not None:
            qs = qs.filter(project_id=project.id)
    else:
        qs = Issue.issue_objects.filter(project_id__in=visible)
    return qs.select_related("state", "type", "project", "estimate_point", "parent__project", "created_by").distinct()[:MAX_ITEMS]


def _estimate(issue):
    point = issue.estimate_point
    if point is None:
        return None
    try:
        return float(point.value)
    except (TypeError, ValueError):
        return None


def build_rows(issues, custom_fields):
    """One dict per item, keyed by normalised column name; plus the lookups needed for display."""
    ids = [i.id for i in issues]
    assignees, labels, custom = defaultdict(list), defaultdict(list), defaultdict(dict)
    for ia in IssueAssignee.objects.filter(issue_id__in=ids).select_related("assignee"):
        assignees[ia.issue_id].append(ia.assignee.display_name)
    for il in IssueLabel.objects.filter(issue_id__in=ids).select_related("label"):
        labels[il.issue_id].append(il.label.name)
    for cv in CustomFieldValue.objects.filter(issue_id__in=ids).select_related("field"):
        custom[cv.issue_id][cv.field_id] = cv.value
    spent = {r["issue_id"]: r["m"] for r in WorkLog.objects.filter(issue_id__in=ids).values("issue_id").annotate(m=Sum("minutes"))}
    rows = {}
    for i in issues:
        key = f"{i.project.identifier}-{i.sequence_id}"
        row = {
            "key": key,
            "name": i.name,
            "type": i.type.name if i.type_id else "",
            "state": i.state.name if i.state_id else "",
            "state_group": i.state.group if i.state_id else "",
            "priority": i.priority,
            "assignees": ", ".join(assignees[i.id]),
            "assignee_count": len(assignees[i.id]),
            "labels": ", ".join(labels[i.id]),
            "project": i.project.name,
            "reporter": i.created_by.display_name if i.created_by_id else "",
            "created_at": i.created_at,
            "updated_at": i.updated_at,
            "start_date": i.start_date,
            "due_date": i.target_date,
            "completed_at": i.completed_at,
            "estimate": _estimate(i),
            "time_spent_hours": round(spent.get(i.id, 0) / 60, 2),
            "parent": f"{i.parent.project.identifier}-{i.parent.sequence_id}" if i.parent_id else "",
        }
        for field in custom_fields:
            if field.id in custom[i.id]:
                row[f"custom:{field.id}"] = custom[i.id][field.id]
                row.setdefault(fm.norm(field.name), custom[i.id][field.id])
        rows[i.id] = row
    return rows


def _display(value):
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    return value


def _month(value):
    return value.strftime("%Y-%m") if value else "None"


def run_chart(config, rows, issues, custom_fields):
    group, metric = config["group_by"], config["metric"]
    totals, order = defaultdict(float), []
    by_id = {i.id: i for i in issues}
    names = {str(f.id): f for f in custom_fields}

    def keys_for(issue_id):
        row = rows[issue_id]
        if group == "assignee":
            return [a for a in row["assignees"].split(", ") if a] or ["Unassigned"]
        if group == "label":
            return [a for a in row["labels"].split(", ") if a] or ["No label"]
        if group == "created_month":
            return [_month(row["created_at"])]
        if group == "due_month":
            return [_month(row["due_date"])]
        if group == "resolved_month":
            return [_month(row["completed_at"])]
        if group.startswith("custom:"):
            value = row.get(group)
            field = names.get(group[7:])
            if isinstance(value, list):
                return [_option(field, v) for v in value] or ["None"]
            return [_option(field, value)] if value not in (None, "") else ["None"]
        return [row.get(group) or "None"]

    for issue_id in by_id:
        row = rows[issue_id]
        value = 1.0 if metric == "count" else float((row["estimate"] if metric == "sum_estimate" else row["time_spent_hours"]) or 0)
        for k in keys_for(issue_id):
            if k not in totals:
                order.append(k)
            totals[k] += value
    if group in ("created_month", "due_month", "resolved_month"):
        order.sort()
    else:
        order.sort(key=lambda k: -totals[k])
    return {
        "kind": "chart",
        "chart": config["chart"],
        "group_by": group,
        "metric": metric,
        "total_items": len(by_id),
        "groups": [{"key": k, "label": str(k).replace("_", " ").title() if group in ("priority", "state_group") else str(k), "value": round(totals[k], 2)} for k in order],
    }


def _option(field, value):
    if field is not None:
        for o in field.options or []:
            if isinstance(o, dict) and str(o.get("id")) == str(value):
                return o.get("label") or str(value)
    return str(value)


def run_table(config, rows, issues, custom_fields):
    wants_children = any("children" in f["formula"].lower() or "subitems" in f["formula"].lower() for f in config["formulas"])
    children = defaultdict(list)
    if wants_children:
        kids = list(
            Issue.issue_objects.filter(parent_id__in=[i.id for i in issues]).select_related("state", "type", "project", "estimate_point", "created_by", "parent__project")[:MAX_ITEMS]
        )
        kid_rows = build_rows(kids, custom_fields)
        for k in kids:
            children[k.parent_id].append(kid_rows[k.id])
    columns = [{"id": c, "label": COLUMN_LABELS.get(c) or next((f.name for f in custom_fields if f"custom:{f.id}" == c), c), "type": "field"} for c in config["columns"]]
    columns += [{"id": f"formula:{f['name']}", "label": f["name"], "type": "formula"} for f in config["formulas"]]
    out_rows = []
    for issue in issues:
        row = rows[issue.id]
        ctx = {"row": {fm.norm(k): v for k, v in row.items() if ":" not in k}, "children": [{fm.norm(k): v for k, v in c.items() if ":" not in k} for c in children[issue.id]]}
        cells = {c["id"]: _display(row.get(c["id"])) for c in columns if c["type"] == "field"}
        errors = {}
        for f in config["formulas"]:
            value, error = fm.compute(f["formula"], ctx)
            cells[f"formula:{f['name']}"] = value
            if error:
                errors[f"formula:{f['name']}"] = error
        out_rows.append({"id": str(issue.id), "key": row["key"], "cells": cells, "errors": errors, "_sort": cells})
    sort = config.get("sort")
    if sort:
        present = [r for r in out_rows if r["_sort"].get(sort) is not None]
        blank = [r for r in out_rows if r["_sort"].get(sort) is None]
        try:
            present.sort(key=lambda r: r["_sort"][sort], reverse=config.get("desc", False))
        except TypeError:
            present.sort(key=lambda r: str(r["_sort"][sort]), reverse=config.get("desc", False))
        out_rows = present + blank
    for r in out_rows:
        r.pop("_sort")
    return {"kind": "table", "columns": columns, "rows": out_rows[: config["limit"]], "total_items": len(out_rows)}


def run_report(config, workspace, user, project=None):
    config = clean_config(config, project)
    issues = list(select_issues(config, workspace, user, project))
    custom_fields = list(CustomField.objects.filter(project_id__in={i.project_id for i in issues}, is_active=True)) if issues else []
    rows = build_rows(issues, custom_fields)
    if config["kind"] == "chart":
        return run_chart(config, rows, issues, custom_fields)
    return run_table(config, rows, issues, custom_fields)


def field_catalogue(workspace, project=None, user=None):
    qs = CustomField.objects.filter(workspace=workspace, is_active=True)
    if project is not None:
        qs = qs.filter(project=project)
    return {
        "columns": [{"id": c, "label": COLUMN_LABELS[c]} for c in COLUMNS],
        "custom_fields": [{"id": f"custom:{f.id}", "label": f.name, "field_type": f.field_type, "project": str(f.project_id)} for f in qs],
        "groups": [{"id": g, "label": g.replace("_", " ").title()} for g in GROUPS],
        "functions": sorted(fm.FUNCTIONS),
    }
