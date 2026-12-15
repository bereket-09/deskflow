# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Apply work item templates to items; snapshot a project into a template and build a project from one."""

from django.db import transaction
from rest_framework.exceptions import ValidationError

from plane.checklists.models import Checklist, ChecklistItem
from plane.db.models import (
    Issue,
    IssueAssignee,
    IssueLabel,
    IssueView,
    Label,
    Project,
    ProjectMember,
    State,
    WorkspaceMember,
)
from plane.db.models.issue_type import IssueType, ProjectIssueType
from plane.workflows.models import Workflow, WorkflowTransition
from plane.workitems.fields import validate_value
from plane.workitems.models import CustomField, CustomFieldValue
from plane.workitems.types import enable_type, workspace_type

PRIORITIES = {"none", "urgent", "high", "medium", "low"}
MAX_SUBITEMS = 50
MAX_CHECKLIST_ITEMS = 200


def _text(value, limit):
    return str(value or "").strip()[:limit]


def clean_template_data(data, project):
    """Validate and normalise the data of a work item template against a project. Raises ValidationError."""
    if not isinstance(data, dict):
        raise ValidationError({"data": "Must be an object."})
    out = {
        "title": _text(data.get("title"), 255),
        "description_html": str(data.get("description_html") or "")[:100_000],
        "priority": data.get("priority") or "none",
        "type_id": None,
        "label_ids": [],
        "assignee_ids": [],
        "fields": {},
        "checklists": [],
        "subitems": [],
    }
    if out["priority"] not in PRIORITIES:
        raise ValidationError({"priority": "Unknown priority."})
    if data.get("type_id"):
        if not IssueType.objects.filter(pk=data["type_id"], workspace_id=project.workspace_id).exists():
            raise ValidationError({"type_id": "Unknown work type."})
        out["type_id"] = str(data["type_id"])
    label_ids = [str(i) for i in data.get("label_ids") or []]
    out["label_ids"] = [
        str(i) for i in Label.objects.filter(project=project, id__in=label_ids).values_list("id", flat=True)
    ]
    assignee_ids = [str(i) for i in data.get("assignee_ids") or []]
    out["assignee_ids"] = [
        str(i)
        for i in ProjectMember.objects.filter(project=project, member_id__in=assignee_ids, is_active=True).values_list(
            "member_id", flat=True
        )
    ]
    fields = data.get("fields") or {}
    if not isinstance(fields, dict):
        raise ValidationError({"fields": "Must be an object."})
    known = {str(f.id): f for f in CustomField.objects.filter(project=project, is_active=True)}
    for field_id, value in fields.items():
        field = known.get(str(field_id))
        if field is None:
            raise ValidationError({"fields": "Unknown custom field."})
        try:
            cleaned = validate_value(field, value)
        except ValueError as exc:
            raise ValidationError({"fields": str(exc)})
        if cleaned is not None:
            out["fields"][str(field_id)] = cleaned
    for checklist in (data.get("checklists") or [])[:20]:
        items = [
            {"text": _text(i.get("text"), 1000), "is_mandatory": bool(i.get("is_mandatory"))}
            for i in (checklist.get("items") or [])[:MAX_CHECKLIST_ITEMS]
            if isinstance(i, dict) and _text(i.get("text"), 1000)
        ]
        out["checklists"].append({"name": _text(checklist.get("name"), 255) or "Checklist", "items": items})
    for sub in (data.get("subitems") or [])[:MAX_SUBITEMS]:
        title = _text(sub.get("title") if isinstance(sub, dict) else sub, 255)
        if not title:
            continue
        priority = sub.get("priority") if isinstance(sub, dict) else None
        out["subitems"].append({"title": title, "priority": priority if priority in PRIORITIES else "none"})
    return out


def _add_assignees(issue, user_ids, actor):
    existing = set(str(i) for i in IssueAssignee.objects.filter(issue=issue).values_list("assignee_id", flat=True))
    IssueAssignee.objects.bulk_create(
        [
            IssueAssignee(
                issue=issue, assignee_id=uid, project_id=issue.project_id, workspace_id=issue.workspace_id, created_by=actor
            )
            for uid in user_ids
            if str(uid) not in existing
        ]
    )


def _add_labels(issue, label_ids, actor):
    existing = set(str(i) for i in IssueLabel.objects.filter(issue=issue).values_list("label_id", flat=True))
    IssueLabel.objects.bulk_create(
        [
            IssueLabel(issue=issue, label_id=lid, project_id=issue.project_id, workspace_id=issue.workspace_id, created_by=actor)
            for lid in label_ids
            if str(lid) not in existing
        ]
    )


@transaction.atomic
def apply_to_issue(template, issue, actor, core=True):
    """Add what the template holds to an existing item. With core=False the title, description, priority and
    type are left alone (the create modal already filled those in)."""
    data = clean_template_data(template.data, issue.project)
    if core:
        update = []
        if data["description_html"] and not (issue.description_html or "").strip("<p></p> "):
            issue.description_html = data["description_html"]
            update.append("description_html")
        if data["priority"] != "none" and issue.priority == "none":
            issue.priority = data["priority"]
            update.append("priority")
        if data["type_id"] and not issue.type_id:
            issue.type_id = data["type_id"]
            update.append("type")
        if update:
            issue.save(update_fields=update + ["updated_at"])
    _add_labels(issue, data["label_ids"], actor)
    _add_assignees(issue, data["assignee_ids"], actor)
    for field_id, value in data["fields"].items():
        CustomFieldValue.objects.update_or_create(
            issue=issue,
            field_id=field_id,
            defaults={"value": value, "project_id": issue.project_id, "workspace_id": issue.workspace_id},
        )
    for index, checklist in enumerate(data["checklists"]):
        created = Checklist.objects.create(
            issue=issue, project_id=issue.project_id, workspace_id=issue.workspace_id, name=checklist["name"],
            sort_order=65535 + index * 1000,
        )
        ChecklistItem.objects.bulk_create(
            [
                ChecklistItem(
                    checklist=created,
                    issue=issue,
                    project_id=issue.project_id,
                    workspace_id=issue.workspace_id,
                    text=item["text"],
                    is_mandatory=item["is_mandatory"],
                    sort_order=65535 + n * 1000,
                )
                for n, item in enumerate(checklist["items"])
            ]
        )
    sub_type = None
    for sub in data["subitems"]:
        if sub_type is None:
            sub_type = workspace_type(issue.workspace, "Sub-task")
            enable_type(issue.project, sub_type)
        Issue.objects.create(
            name=sub["title"],
            parent=issue,
            project_id=issue.project_id,
            workspace_id=issue.workspace_id,
            priority=sub["priority"],
            type=sub_type,
            created_by=actor,
        )
    return issue


@transaction.atomic
def create_issue_from_template(template, project, actor, overrides=None):
    overrides = overrides or {}
    data = clean_template_data(template.data, project)
    name = _text(overrides.get("name"), 255) or data["title"]
    if not name:
        raise ValidationError({"name": "A title is required."})
    state = State.objects.filter(project=project, default=True).first()
    issue = Issue.objects.create(
        name=name,
        description_html=overrides.get("description_html") or data["description_html"] or "<p></p>",
        priority=data["priority"],
        type_id=data["type_id"],
        state=state,
        project=project,
        workspace_id=project.workspace_id,
        created_by=actor,
    )
    apply_to_issue(template, issue, actor, core=False)
    return issue


# ------------------------------------------------------------ project templates

PROJECT_FLAGS = (
    "module_view",
    "cycle_view",
    "issue_views_view",
    "page_view",
    "intake_view",
    "is_time_tracking_enabled",
    "is_issue_type_enabled",
    "guest_view_all_features",
    "network",
    "archive_in",
    "close_in",
    "timezone",
)


def snapshot_project(project):
    """Everything about a project's setup, keyed by names so it can be rebuilt in another project."""
    states = list(State.objects.filter(project=project).order_by("sequence"))
    state_name = {str(s.id): s.name for s in states}
    types = list(
        ProjectIssueType.objects.filter(project=project).select_related("issue_type").order_by("level")
    )
    type_name = {str(t.issue_type_id): t.issue_type.name for t in types}
    snap = {
        "settings": {k: getattr(project, k) for k in PROJECT_FLAGS},
        "states": [
            {
                "name": s.name,
                "color": s.color,
                "group": s.group,
                "default": s.default,
                "sequence": s.sequence,
                "description": s.description,
            }
            for s in states
        ],
        "labels": [
            {"name": label.name, "color": label.color, "description": label.description}
            for label in Label.objects.filter(project=project).order_by("sort_order", "name")
        ],
        "work_types": [t.issue_type.name for t in types],
        "custom_fields": [
            {
                "name": f.name,
                "field_type": f.field_type,
                "description": f.description,
                "options": f.options,
                "type_names": [type_name[str(i)] for i in f.type_ids or [] if str(i) in type_name],
                "visible_to_customers": f.visible_to_customers,
                "sort_order": f.sort_order,
            }
            for f in CustomField.objects.filter(project=project, is_active=True)
        ],
        "workflow": None,
        "views": [
            {
                "name": v.name,
                "description": v.description,
                "filters": v.filters,
                "display_filters": v.display_filters,
                "display_properties": v.display_properties,
                "rich_filters": v.rich_filters,
                "access": v.access,
                "logo_props": v.logo_props,
            }
            for v in IssueView.objects.filter(project=project, archived_at__isnull=True)
        ],
        "board": None,
        "work_item_templates": [],
        "checklist_templates": [],
    }
    workflow = Workflow.objects.filter(project=project).first()
    if workflow:
        snap["workflow"] = {
            "is_enabled": workflow.is_enabled,
            "allow_any_to_done": workflow.allow_any_to_done,
            "allow_from_any_to_cancelled": workflow.allow_from_any_to_cancelled,
            "set_resolution_on_done": workflow.set_resolution_on_done,
            "transitions": [
                {
                    "from": state_name.get(str(t.from_state_id)) if t.from_state_id else None,
                    "to": state_name.get(str(t.to_state_id)),
                    "name": t.name,
                    "conditions": t.conditions,
                    "validators": t.validators,
                    "post_functions": t.post_functions,
                    "sort_order": t.sort_order,
                }
                for t in workflow.transitions.all()
            ],
        }
    from plane.agile.models import BoardConfig

    board = BoardConfig.objects.filter(project=project).first()
    if board:
        snap["board"] = {
            "columns": [
                {
                    "name": c.get("name"),
                    "state_names": [state_name[str(i)] for i in c.get("state_ids") or [] if str(i) in state_name],
                    "min": c.get("min"),
                    "max": c.get("max"),
                }
                for c in board.columns or []
            ],
            "swimlane": board.swimlane,
            "card_fields": board.card_fields,
            "estimation": board.estimation,
        }
    from plane.checklists.models import ChecklistTemplate
    from plane.templates.models import WorkItemTemplate

    label_name = {str(label.id): label.name for label in Label.objects.filter(project=project)}
    field_name = {str(f.id): f.name for f in CustomField.objects.filter(project=project)}
    for t in WorkItemTemplate.objects.filter(project=project):
        d = dict(t.data)
        d["label_names"] = [label_name[i] for i in d.pop("label_ids", []) if i in label_name]
        d["type_name"] = type_name.get(str(d.pop("type_id", "") or ""))
        d["field_values"] = {field_name[k]: v for k, v in (d.pop("fields", {}) or {}).items() if k in field_name}
        d.pop("assignee_ids", None)
        snap["work_item_templates"].append({"name": t.name, "description": t.description, "data": d})
    snap["checklist_templates"] = [
        {"name": c.name, "items": c.items} for c in ChecklistTemplate.objects.filter(project=project)
    ]
    return snap


@transaction.atomic
def create_project_from_template(template, workspace, user, name, identifier, description=""):
    """Build a new project. The caller becomes its admin."""
    from plane.agile.models import BoardConfig
    from plane.checklists.models import ChecklistTemplate
    from plane.templates.models import WorkItemTemplate

    name = _text(name, 255)
    identifier = _text(identifier, 12).upper()
    if not name or not identifier:
        raise ValidationError({"name": "A name and an identifier are required."})
    if not identifier.isalnum():
        raise ValidationError({"identifier": "Use letters and numbers only."})
    if Project.objects.filter(workspace=workspace, identifier__iexact=identifier).exists():
        raise ValidationError({"identifier": "That identifier is already used."})
    if Project.objects.filter(workspace=workspace, name__iexact=name).exists():
        raise ValidationError({"name": "A project with that name already exists."})
    snap = template.data
    cfg = {k: v for k, v in (snap.get("settings") or {}).items() if k in PROJECT_FLAGS}
    project = Project.objects.create(
        name=name, identifier=identifier, workspace=workspace, description=description, created_by=user, **cfg
    )
    ProjectMember.objects.create(project=project, member=user, role=20, workspace=workspace)

    states = {}
    for s in snap.get("states") or []:
        states[s["name"]] = State.objects.create(
            project=project,
            workspace=workspace,
            name=s["name"],
            color=s.get("color") or "#60646C",
            group=s.get("group") or "backlog",
            default=bool(s.get("default")),
            sequence=s.get("sequence") or 65535,
            description=s.get("description") or "",
            created_by=user,
        )
    default = next((s for s in states.values() if s.default), None)
    if default:
        Project.objects.filter(pk=project.pk).update(default_state=default)

    labels = {}
    for label in snap.get("labels") or []:
        labels[label["name"]] = Label.objects.create(
            project=project,
            workspace=workspace,
            name=label["name"],
            color=label.get("color") or "",
            description=label.get("description") or "",
            created_by=user,
        )

    types = {}
    for type_name in snap.get("work_types") or []:
        t = workspace_type(workspace, type_name)
        enable_type(project, t)
        types[type_name] = t

    fields = {}
    for f in snap.get("custom_fields") or []:
        fields[f["name"]] = CustomField.objects.create(
            project=project,
            name=f["name"],
            field_type=f["field_type"],
            description=f.get("description") or "",
            options=f.get("options") or [],
            type_ids=[str(types[n].id) for n in f.get("type_names") or [] if n in types],
            visible_to_customers=bool(f.get("visible_to_customers")),
            sort_order=f.get("sort_order") or 65535,
        )

    wf = snap.get("workflow")
    if wf:
        workflow = Workflow.objects.create(
            project=project,
            is_enabled=wf.get("is_enabled", False),
            allow_any_to_done=wf.get("allow_any_to_done", False),
            allow_from_any_to_cancelled=wf.get("allow_from_any_to_cancelled", True),
            set_resolution_on_done=wf.get("set_resolution_on_done", True),
        )
        for t in wf.get("transitions") or []:
            if t.get("to") not in states or (t.get("from") and t["from"] not in states):
                continue
            WorkflowTransition.objects.create(
                workflow=workflow,
                project=project,
                from_state=states[t["from"]] if t.get("from") else None,
                to_state=states[t["to"]],
                name=t.get("name") or "",
                conditions=t.get("conditions") or {},
                validators=t.get("validators") or {},
                post_functions=t.get("post_functions") or {},
                sort_order=t.get("sort_order") or 65535,
            )

    for v in snap.get("views") or []:
        IssueView.objects.create(
            workspace=workspace,
            project=project,
            owned_by=user,
            created_by=user,
            name=v["name"],
            description=v.get("description") or "",
            filters=v.get("filters") or {},
            display_filters=v.get("display_filters") or {},
            display_properties=v.get("display_properties") or {},
            rich_filters=v.get("rich_filters") or {},
            access=v.get("access", 1),
            logo_props=v.get("logo_props") or {},
        )

    board = snap.get("board")
    if board:
        BoardConfig.objects.create(
            project=project,
            columns=[
                {
                    "id": f"col-{i}",
                    "name": c.get("name"),
                    "state_ids": [str(states[n].id) for n in c.get("state_names") or [] if n in states],
                    "min": c.get("min"),
                    "max": c.get("max"),
                }
                for i, c in enumerate(board.get("columns") or [])
            ],
            swimlane=board.get("swimlane") or "none",
            card_fields=board.get("card_fields") or [],
            estimation=board.get("estimation") or "points",
        )

    for c in snap.get("checklist_templates") or []:
        ChecklistTemplate.objects.create(workspace=workspace, project=project, name=c["name"], items=c.get("items") or [])
    for t in snap.get("work_item_templates") or []:
        d = dict(t.get("data") or {})
        d["label_ids"] = [str(labels[n].id) for n in d.pop("label_names", []) if n in labels]
        type_name = d.pop("type_name", None)
        d["type_id"] = str(types[type_name].id) if type_name in types else None
        d["fields"] = {str(fields[k].id): v for k, v in (d.pop("field_values", {}) or {}).items() if k in fields}
        WorkItemTemplate.objects.create(
            workspace=workspace, project=project, name=t["name"], description=t.get("description") or "", data=d,
            created_by=user,
        )
    return project


def ensure_workspace_member(workspace, user):
    return WorkspaceMember.objects.filter(workspace=workspace, member=user, is_active=True, role__gte=15).exists()
