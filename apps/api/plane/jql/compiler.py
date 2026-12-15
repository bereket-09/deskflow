# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Compile a parsed JQL AST into a permission-scoped Django QuerySet over Issue.issue_objects."""

from dataclasses import dataclass
from datetime import datetime, time, timedelta
import re
from uuid import UUID

from django.db.models import Case, F, FloatField, IntegerField, OuterRef, Q, Subquery, Value, When
from django.db.models.functions import Cast, Coalesce
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from plane.agile.models import ACTIVE, CLOSED, PLANNED
from plane.agile.services import derive_status
from plane.db.models import (
    Cycle,
    CycleIssue,
    EstimatePoint,
    Issue,
    IssueAssignee,
    IssueLabel,
    IssueSubscriber,
    Project,
    ProjectMember,
    User,
)
from plane.jql.errors import JqlError
from plane.jql.parser import (
    BoolExpr,
    Clause,
    EmptyValue,
    ExprNode,
    FunctionCall,
    JqlQuery,
    NotExpr,
    OrderByItem,
    ValueNode,
    parse_jql,
)
from plane.workitems.models import IssueComponent, IssueRelease

MEMBER_ROLE = 15

PRIORITY_MAP = {
    "urgent": "urgent",
    "highest": "urgent",
    "critical": "urgent",
    "blocker": "urgent",
    "high": "high",
    "medium": "medium",
    "normal": "medium",
    "low": "low",
    "none": "none",
    "lowest": "none",
}

PRIORITY_RANK = {"none": 0, "low": 1, "medium": 2, "high": 3, "urgent": 4}

STATUS_CATEGORY_MAP = {
    "to do": ["backlog", "unstarted"],
    "todo": ["backlog", "unstarted"],
    "new": ["backlog", "unstarted"],
    "backlog": ["backlog"],
    "unstarted": ["unstarted"],
    "in progress": ["started"],
    "indeterminate": ["started"],
    "started": ["started"],
    "done": ["completed"],
    "complete": ["completed"],
    "completed": ["completed"],
    "cancelled": ["cancelled"],
    "canceled": ["cancelled"],
}

REL_DATE_RE = re.compile(r"^([+-]?\d+)\s*([mhdw])$", re.IGNORECASE)
ISSUE_KEY_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)-(\d+)$")

UNRESOLVED_Q = (
    Q(wi_extra__isnull=True)
    | Q(wi_extra__resolution="")
    | Q(wi_extra__resolution__isnull=True)
)


@dataclass
class CompiledJql:
    queryset: object
    q: Q
    order_by: tuple[OrderByItem, ...]
    ast: JqlQuery
    visible_project_ids: list


def _parse_uuid(raw: str) -> UUID | None:
    try:
        return UUID(str(raw).strip())
    except (ValueError, TypeError, AttributeError):
        return None


def _parse_issue_key(raw: str) -> tuple[str, int] | None:
    m = ISSUE_KEY_RE.match(raw.strip())
    if not m:
        return None
    return m.group(1).upper(), int(m.group(2))


def _parse_float(raw: str) -> float | None:
    try:
        return float(raw.strip())
    except (ValueError, TypeError):
        return None


def _delta_from_rel(text: str) -> timedelta | None:
    m = REL_DATE_RE.match(text.strip())
    if not m:
        return None
    amount = int(m.group(1))
    unit = m.group(2).lower()
    if unit == "m":
        return timedelta(minutes=amount)
    if unit == "h":
        return timedelta(hours=amount)
    if unit == "d":
        return timedelta(days=amount)
    if unit == "w":
        return timedelta(weeks=amount)
    return None


@dataclass(frozen=True)
class ResolvedDate:
    dt: datetime
    is_date_only: bool = False


class _Compiler:
    def __init__(self, workspace, user, now=None, tz=None, visible_project_ids=None):
        self.workspace = workspace
        self.user = user
        self.now = now or timezone.now()
        self.tz = tz or timezone.get_current_timezone()
        if visible_project_ids is None:
            if user is None or not getattr(user, "is_authenticated", False):
                self.visible_project_ids = []
            else:
                self.visible_project_ids = list(
                    ProjectMember.objects.filter(
                        workspace=workspace,
                        member=user,
                        is_active=True,
                        role__gte=MEMBER_ROLE,
                        project__archived_at__isnull=True,
                        project__deleted_at__isnull=True,
                    ).values_list("project_id", flat=True)
                )
        else:
            self.visible_project_ids = list(visible_project_ids)
        self._cycles_cache = None
        self._estimate_points_cache = None

    def compile(self, ast: JqlQuery) -> CompiledJql:
        base_q = Q(workspace=self.workspace, project_id__in=self.visible_project_ids)
        if ast.where is not None:
            where_q = self._compile_expr(ast.where)
            full_q = base_q & where_q
        else:
            full_q = base_q

        qs = Issue.issue_objects.filter(full_q)
        qs, order_args = self._apply_order_by(qs, ast.order_by)
        if order_args:
            qs = qs.order_by(*order_args)
        else:
            qs = qs.order_by("-updated_at")
        return CompiledJql(
            queryset=qs,
            q=full_q,
            order_by=ast.order_by,
            ast=ast,
            visible_project_ids=self.visible_project_ids,
        )

    def _compile_expr(self, node: ExprNode) -> Q:
        if isinstance(node, BoolExpr):
            if node.op == "AND":
                q = self._compile_expr(node.children[0])
                for child in node.children[1:]:
                    q = q & self._compile_expr(child)
                return q
            q = self._compile_expr(node.children[0])
            for child in node.children[1:]:
                q = q | self._compile_expr(child)
            return q
        if isinstance(node, NotExpr):
            return ~self._compile_expr(node.expr)
        assert isinstance(node, Clause)
        return self._compile_clause(node)

    def _compile_clause(self, clause: Clause) -> Q:
        field = clause.canonical_field
        op = clause.operator

        dispatch = {
            "project": self._compile_project,
            "key": self._compile_key,
            "summary": self._compile_summary,
            "description": self._compile_description,
            "text": self._compile_text,
            "status": self._compile_status,
            "statusCategory": self._compile_status_category,
            "assignee": self._compile_assignee,
            "reporter": self._compile_reporter,
            "creator": self._compile_creator,
            "type": self._compile_type,
            "priority": self._compile_priority,
            "labels": self._compile_labels,
            "sprint": self._compile_sprint,
            "parent": self._compile_parent,
            "epic": self._compile_parent,
            "fixVersion": self._compile_fix_version,
            "affectedVersion": self._compile_affected_version,
            "component": self._compile_component,
            "resolution": self._compile_resolution,
            "created": self._compile_created,
            "updated": self._compile_updated,
            "resolved": self._compile_resolved,
            "due": self._compile_due,
            "watcher": self._compile_watcher,
            "estimate": self._compile_estimate,
        }
        handler = dispatch[field]
        return handler(clause, op)

    # --- Helpers for values ---

    def _as_list(self, clause: Clause) -> list[ValueNode]:
        if clause.value is None:
            return []
        if isinstance(clause.value, tuple):
            return list(clause.value)
        return [clause.value]

    def _expect_literal_str(self, val: ValueNode, field_name: str) -> str:
        if isinstance(val, FunctionCall):
            raise JqlError(
                f"Function '{val.name}()' is not valid for field '{field_name}'.",
                val.pos,
            )
        if isinstance(val, EmptyValue):
            return ""
        return val.value

    def _is_empty_op(self, clause: Clause) -> bool | None:
        """Return True for IS EMPTY / = EMPTY, False for IS NOT EMPTY / != EMPTY, else None."""
        op = clause.operator
        if op == "IS EMPTY":
            return True
        if op == "IS NOT EMPTY":
            return False
        if isinstance(clause.value, EmptyValue):
            if op == "=":
                return True
            if op == "!=":
                return False
            raise JqlError(
                f"Operator '{op}' cannot be used with EMPTY at position {clause.val_pos}.",
                clause.val_pos,
            )
        return None

    # --- Project ---

    def _compile_project(self, clause: Clause, op: str) -> Q:
        empty = self._is_empty_op(clause)
        if empty is not None:
            return Q(pk__in=[]) if empty else Q()

        vals = self._as_list(clause)
        if op in ("~", "!~"):
            s = self._expect_literal_str(vals[0], clause.field)
            q = Q(project__identifier__icontains=s) | Q(project__name__icontains=s)
            return q if op == "~" else ~q

        parts = []
        for v in vals:
            s = self._expect_literal_str(v, clause.field)
            uid = _parse_uuid(s)
            p = Q(project__identifier__iexact=s) | Q(project__name__iexact=s)
            if uid:
                p = p | Q(project_id=uid)
            parts.append(p)
        combined = parts[0]
        for p in parts[1:]:
            combined = combined | p
        return ~combined if op in ("!=", "NOT IN") else combined

    # --- Key ---

    def _compile_key(self, clause: Clause, op: str) -> Q:
        empty = self._is_empty_op(clause)
        if empty is not None:
            return Q(pk__in=[]) if empty else Q()

        vals = self._as_list(clause)
        if op in ("~", "!~"):
            s = self._expect_literal_str(vals[0], clause.field).strip()
            parsed = _parse_issue_key(s)
            if parsed:
                proj, seq = parsed
                q = Q(project__identifier__iexact=proj, sequence_id=seq)
            else:
                q = Q(project__identifier__icontains=s)
                if s.isdigit():
                    q = q | Q(sequence_id=int(s))
            return q if op == "~" else ~q

        if op in (">", ">=", "<", "<="):
            s = self._expect_literal_str(vals[0], clause.field)
            parsed = _parse_issue_key(s)
            if not parsed:
                raise JqlError(f"Invalid issue key '{s}' for operator '{op}'.", vals[0].pos)
            proj, seq = parsed
            lookup = {">": "gt", ">=": "gte", "<": "lt", "<=": "lte"}[op]
            return Q(project__identifier__iexact=proj, **{f"sequence_id__{lookup}": seq})

        parts = []
        for v in vals:
            s = self._expect_literal_str(v, clause.field)
            parsed = _parse_issue_key(s)
            if parsed:
                proj, seq = parsed
                parts.append(Q(project__identifier__iexact=proj, sequence_id=seq))
            else:
                uid = _parse_uuid(s)
                if uid:
                    parts.append(Q(id=uid))
        if not parts:
            return Q() if op in ("!=", "NOT IN") else Q(pk__in=[])
        combined = parts[0]
        for p in parts[1:]:
            combined = combined | p
        return ~combined if op in ("!=", "NOT IN") else combined

    # --- Summary / Description / Text ---

    def _compile_summary(self, clause: Clause, op: str) -> Q:
        empty = self._is_empty_op(clause)
        if empty is not None:
            e_q = Q(name="") | Q(name__isnull=True)
            return e_q if empty else ~e_q

        vals = self._as_list(clause)
        if op in ("~", "!~"):
            s = self._expect_literal_str(vals[0], clause.field)
            q = Q(name__icontains=s)
            return q if op == "~" else ~q

        parts = [Q(name__iexact=self._expect_literal_str(v, clause.field)) for v in vals]
        combined = parts[0]
        for p in parts[1:]:
            combined = combined | p
        return ~combined if op in ("!=", "NOT IN") else combined

    def _compile_description(self, clause: Clause, op: str) -> Q:
        empty = self._is_empty_op(clause)
        if empty is not None:
            e_q = Q(description_stripped__isnull=True) | Q(description_stripped="")
            return e_q if empty else (Q(description_stripped__isnull=False) & ~Q(description_stripped=""))

        s = self._expect_literal_str(self._as_list(clause)[0], clause.field)
        if op in ("~", "!~"):
            if op == "~":
                return Q(description_stripped__icontains=s)
            return Q(description_stripped__isnull=True) | ~Q(description_stripped__icontains=s)
        if op == "=":
            return Q(description_stripped__iexact=s)
        return Q(description_stripped__isnull=True) | ~Q(description_stripped__iexact=s)

    def _compile_text(self, clause: Clause, op: str) -> Q:
        empty = self._is_empty_op(clause)
        if empty is not None:
            e_q = (Q(name="") | Q(name__isnull=True)) & (
                Q(description_stripped__isnull=True) | Q(description_stripped="")
            )
            return e_q if empty else ~e_q

        s = self._expect_literal_str(self._as_list(clause)[0], clause.field)
        pos_q = Q(name__icontains=s) | Q(description_stripped__icontains=s)
        if op in ("=", "~"):
            return pos_q
        # Negate safely avoiding SQL NULL trap on description_stripped
        return ~Q(name__icontains=s) & (
            Q(description_stripped__isnull=True) | ~Q(description_stripped__icontains=s)
        )

    # --- Status & StatusCategory ---

    def _compile_status(self, clause: Clause, op: str) -> Q:
        empty = self._is_empty_op(clause)
        if empty is not None:
            return Q(state__isnull=True) if empty else Q(state__isnull=False)

        vals = self._as_list(clause)
        if op in ("~", "!~"):
            s = self._expect_literal_str(vals[0], clause.field)
            if op == "~":
                return Q(state__name__icontains=s)
            return Q(state__isnull=True) | ~Q(state__name__icontains=s)

        parts = []
        for v in vals:
            s = self._expect_literal_str(v, clause.field)
            uid = _parse_uuid(s)
            p = Q(state__name__iexact=s)
            if uid:
                p = p | Q(state_id=uid)
            parts.append(p)
        combined = parts[0]
        for p in parts[1:]:
            combined = combined | p
        if op in ("!=", "NOT IN"):
            return Q(state__isnull=True) | ~combined
        return combined

    def _compile_status_category(self, clause: Clause, op: str) -> Q:
        empty = self._is_empty_op(clause)
        if empty is not None:
            return Q(state__isnull=True) if empty else Q(state__isnull=False)

        groups: list[str] = []
        for v in self._as_list(clause):
            s = self._expect_literal_str(v, clause.field).strip().lower()
            mapped = STATUS_CATEGORY_MAP.get(s)
            if mapped:
                groups.extend(mapped)
        if not groups:
            return Q() if op in ("!=", "NOT IN") else Q(pk__in=[])
        q = Q(state__group__in=groups)
        if op in ("!=", "NOT IN"):
            return Q(state__isnull=True) | ~q
        return q

    # --- Type ---

    def _compile_type(self, clause: Clause, op: str) -> Q:
        empty = self._is_empty_op(clause)
        if empty is not None:
            return Q(type__isnull=True) if empty else Q(type__isnull=False)

        vals = self._as_list(clause)
        if op in ("~", "!~"):
            s = self._expect_literal_str(vals[0], clause.field)
            if op == "~":
                return Q(type__name__icontains=s)
            return Q(type__isnull=True) | ~Q(type__name__icontains=s)

        parts = []
        for v in vals:
            s = self._expect_literal_str(v, clause.field)
            uid = _parse_uuid(s)
            p = Q(type__name__iexact=s)
            if uid:
                p = p | Q(type_id=uid)
            parts.append(p)
        combined = parts[0]
        for p in parts[1:]:
            combined = combined | p
        if op in ("!=", "NOT IN"):
            return Q(type__isnull=True) | ~combined
        return combined

    # --- Priority ---

    def _compile_priority(self, clause: Clause, op: str) -> Q:
        empty = self._is_empty_op(clause)
        if empty is not None:
            e_q = Q(priority="none") | Q(priority__isnull=True) | Q(priority="")
            return e_q if empty else ~e_q

        vals = self._as_list(clause)
        if op in (">", ">=", "<", "<="):
            raw = self._expect_literal_str(vals[0], clause.field)
            mapped = PRIORITY_MAP.get(raw.strip().lower())
            if mapped is None:
                raise JqlError(f"Priority '{raw}' does not exist.", vals[0].pos)
            target_rank = PRIORITY_RANK[mapped]
            cmp_map = {
                ">": lambda r: r > target_rank,
                ">=": lambda r: r >= target_rank,
                "<": lambda r: r < target_rank,
                "<=": lambda r: r <= target_rank,
            }[op]
            matching = [k for k, r in PRIORITY_RANK.items() if cmp_map(r)]
            return Q(priority__in=matching) if matching else Q(pk__in=[])

        mapped_vals = []
        for v in vals:
            raw = self._expect_literal_str(v, clause.field)
            mapped = PRIORITY_MAP.get(raw.strip().lower())
            if mapped:
                mapped_vals.append(mapped)
        if not mapped_vals:
            return Q() if op in ("!=", "NOT IN") else Q(pk__in=[])
        q = Q(priority__in=mapped_vals)
        return ~q if op in ("!=", "NOT IN") else q

    # --- Users (assignee, reporter, creator, watcher) ---

    def _resolve_user_ids(self, val: ValueNode, field_name: str, fuzzy: bool = False) -> list:
        if isinstance(val, EmptyValue):
            return []
        if isinstance(val, FunctionCall):
            fn = val.name.lower()
            if fn == "currentuser":
                if val.args:
                    raise JqlError(f"Function 'currentUser()' takes no arguments at position {val.pos}.", val.pos)
                if self.user and getattr(self.user, "is_authenticated", False):
                    return [self.user.id]
                return []
            if fn == "membersof":
                if len(val.args) != 1:
                    raise JqlError(
                        f"Function 'membersOf()' expects 1 project key argument at position {val.pos}.",
                        val.pos,
                    )
                key = val.args[0].value.strip()
                proj_ids = list(
                    Project.objects.filter(
                        workspace=self.workspace,
                        id__in=self.visible_project_ids,
                    )
                    .filter(Q(identifier__iexact=key) | Q(name__iexact=key))
                    .values_list("id", flat=True)
                )
                if not proj_ids:
                    return []
                return list(
                    ProjectMember.objects.filter(
                        workspace=self.workspace,
                        project_id__in=proj_ids,
                        is_active=True,
                        role__gte=MEMBER_ROLE,
                    ).values_list("member_id", flat=True)
                )
            raise JqlError(f"Function '{val.name}()' is not valid for field '{field_name}'.", val.pos)

        raw = val.value.strip()
        if not raw:
            return []
        ws_users = User.objects.filter(
            member_workspace__workspace=self.workspace,
            member_workspace__is_active=True,
            member_workspace__deleted_at__isnull=True,
        )
        uid = _parse_uuid(raw)
        if fuzzy:
            q = Q(display_name__icontains=raw) | Q(email__icontains=raw) | Q(username__icontains=raw)
        else:
            q = (
                Q(display_name__iexact=raw)
                | Q(email__iexact=raw)
                | Q(email__istartswith=f"{raw}@")
                | Q(username__iexact=raw)
            )
        if uid:
            q = q | Q(id=uid)
        return list(ws_users.filter(q).values_list("id", flat=True).distinct())

    def _resolve_user_list(self, clause: Clause) -> list:
        fuzzy = clause.operator in ("~", "!~")
        uids: list = []
        for v in self._as_list(clause):
            uids.extend(self._resolve_user_ids(v, clause.field, fuzzy=fuzzy))
        return list(dict.fromkeys(uids))

    def _compile_assignee(self, clause: Clause, op: str) -> Q:
        empty = self._is_empty_op(clause)
        if empty is not None:
            assigned = IssueAssignee.objects.filter(workspace=self.workspace).values("issue_id")
            return ~Q(id__in=assigned) if empty else Q(id__in=assigned)

        uids = self._resolve_user_list(clause)
        if not uids:
            return Q() if op in ("!=", "NOT IN", "!~") else Q(pk__in=[])
        matched = IssueAssignee.objects.filter(workspace=self.workspace, assignee_id__in=uids).values("issue_id")
        if op in ("!=", "NOT IN", "!~"):
            return ~Q(id__in=matched)
        return Q(id__in=matched)

    def _compile_watcher(self, clause: Clause, op: str) -> Q:
        empty = self._is_empty_op(clause)
        if empty is not None:
            watched = IssueSubscriber.objects.filter(workspace=self.workspace).values("issue_id")
            return ~Q(id__in=watched) if empty else Q(id__in=watched)

        uids = self._resolve_user_list(clause)
        if not uids:
            return Q() if op in ("!=", "NOT IN", "!~") else Q(pk__in=[])
        matched = IssueSubscriber.objects.filter(workspace=self.workspace, subscriber_id__in=uids).values("issue_id")
        if op in ("!=", "NOT IN", "!~"):
            return ~Q(id__in=matched)
        return Q(id__in=matched)

    def _compile_creator(self, clause: Clause, op: str) -> Q:
        empty = self._is_empty_op(clause)
        if empty is not None:
            return Q(created_by__isnull=True) if empty else Q(created_by__isnull=False)

        uids = self._resolve_user_list(clause)
        if not uids:
            return Q() if op in ("!=", "NOT IN", "!~") else Q(pk__in=[])
        if op in ("!=", "NOT IN", "!~"):
            return Q(created_by__isnull=True) | ~Q(created_by_id__in=uids)
        return Q(created_by_id__in=uids)

    def _compile_reporter(self, clause: Clause, op: str) -> Q:
        empty = self._is_empty_op(clause)
        if empty is not None:
            e_q = Q(wi_extra__reporter__isnull=True) & Q(created_by__isnull=True)
            return e_q if empty else (Q(wi_extra__reporter__isnull=False) | Q(created_by__isnull=False))

        uids = self._resolve_user_list(clause)
        if not uids:
            return Q() if op in ("!=", "NOT IN", "!~") else Q(pk__in=[])
        pos_q = Q(wi_extra__reporter_id__in=uids) | (
            Q(wi_extra__reporter__isnull=True) & Q(created_by_id__in=uids)
        )
        if op in ("!=", "NOT IN", "!~"):
            return (Q(wi_extra__reporter__isnull=False) & ~Q(wi_extra__reporter_id__in=uids)) | (
                Q(wi_extra__reporter__isnull=True)
                & (Q(created_by__isnull=True) | ~Q(created_by_id__in=uids))
            )
        return pos_q

    # --- Labels ---

    def _compile_labels(self, clause: Clause, op: str) -> Q:
        empty = self._is_empty_op(clause)
        if empty is not None:
            all_labeled = IssueLabel.objects.filter(workspace=self.workspace).values("issue_id")
            return ~Q(id__in=all_labeled) if empty else Q(id__in=all_labeled)

        vals = self._as_list(clause)
        if op in ("~", "!~"):
            s = self._expect_literal_str(vals[0], clause.field)
            matched = IssueLabel.objects.filter(workspace=self.workspace, label__name__icontains=s).values(
                "issue_id"
            )
            return ~Q(id__in=matched) if op == "!~" else Q(id__in=matched)

        q = Q()
        for idx, v in enumerate(vals):
            s = self._expect_literal_str(v, clause.field)
            part = Q(label__name__iexact=s)
            uid = _parse_uuid(s)
            if uid:
                part = part | Q(label_id=uid)
            q = part if idx == 0 else (q | part)
        matched = IssueLabel.objects.filter(workspace=self.workspace).filter(q).values("issue_id")
        return ~Q(id__in=matched) if op in ("!=", "NOT IN") else Q(id__in=matched)

    # --- Sprints ---

    def _all_workspace_cycles(self):
        if self._cycles_cache is None:
            cycles = list(
                Cycle.objects.filter(
                    workspace=self.workspace, project_id__in=self.visible_project_ids
                ).select_related("sprint_state")
            )
            self._cycles_cache = [
                (c, derive_status(c, getattr(c, "sprint_state", None), self.now)) for c in cycles
            ]
        return self._cycles_cache

    def _compile_sprint(self, clause: Clause, op: str) -> Q:
        empty = self._is_empty_op(clause)
        if empty is not None:
            all_in_sprint = CycleIssue.objects.filter(workspace=self.workspace).values("issue_id")
            return ~Q(id__in=all_in_sprint) if empty else Q(id__in=all_in_sprint)

        vals = self._as_list(clause)
        cycle_q = Q()
        has_cond = False
        explicit_ids: list = []

        for v in vals:
            if isinstance(v, FunctionCall):
                fn = v.name.lower()
                if fn not in ("opensprints", "closedsprints", "futuresprints"):
                    raise JqlError(
                        f"Function '{v.name}()' is not valid for field '{clause.field}'.",
                        v.pos,
                    )
                if v.args:
                    raise JqlError(f"Function '{v.name}()' takes no arguments at position {v.pos}.", v.pos)
                target_statuses = {
                    "opensprints": (PLANNED, ACTIVE),
                    "closedsprints": (CLOSED,),
                    "futuresprints": (PLANNED,),
                }[fn]
                explicit_ids.extend(c.id for c, st in self._all_workspace_cycles() if st in target_statuses)
                has_cond = True
            elif isinstance(v, EmptyValue):
                continue
            else:
                s = v.value
                if op in ("~", "!~"):
                    part = Q(cycle__name__icontains=s)
                else:
                    part = Q(cycle__name__iexact=s)
                    uid = _parse_uuid(s)
                    if uid:
                        part = part | Q(cycle_id=uid)
                cycle_q = part if not has_cond else (cycle_q | part)
                has_cond = True

        if explicit_ids:
            id_q = Q(cycle_id__in=explicit_ids)
            cycle_q = (cycle_q | id_q) if cycle_q else id_q

        if not has_cond or (not cycle_q and not explicit_ids):
            return Q() if op in ("!=", "NOT IN", "!~") else Q(pk__in=[])

        matched = CycleIssue.objects.filter(workspace=self.workspace).filter(cycle_q).values("issue_id")
        return ~Q(id__in=matched) if op in ("!=", "NOT IN", "!~") else Q(id__in=matched)

    # --- Parent / Epic ---

    def _compile_parent(self, clause: Clause, op: str) -> Q:
        empty = self._is_empty_op(clause)
        if empty is not None:
            return Q(parent__isnull=True) if empty else Q(parent__isnull=False)

        vals = self._as_list(clause)
        if op in ("~", "!~"):
            s = self._expect_literal_str(vals[0], clause.field)
            parsed = _parse_issue_key(s)
            if parsed:
                proj, seq = parsed
                q = Q(parent__project__identifier__iexact=proj, parent__sequence_id=seq)
            else:
                q = Q(parent__name__icontains=s) | Q(parent__project__identifier__icontains=s)
            if op == "!~":
                return Q(parent__isnull=True) | ~q
            return q

        parts = []
        for v in vals:
            s = self._expect_literal_str(v, clause.field)
            parsed = _parse_issue_key(s)
            if parsed:
                proj, seq = parsed
                parts.append(Q(parent__project__identifier__iexact=proj, parent__sequence_id=seq))
            else:
                uid = _parse_uuid(s)
                if uid:
                    parts.append(Q(parent_id=uid))
        if not parts:
            return Q() if op in ("!=", "NOT IN") else Q(pk__in=[])
        combined = parts[0]
        for p in parts[1:]:
            combined = combined | p
        if op in ("!=", "NOT IN"):
            return Q(parent__isnull=True) | ~combined
        return combined

    # --- Versions & Components ---

    def _compile_version(self, clause: Clause, op: str, kind: str) -> Q:
        empty = self._is_empty_op(clause)
        if empty is not None:
            linked = IssueRelease.objects.filter(workspace=self.workspace, kind=kind).values("issue_id")
            return ~Q(id__in=linked) if empty else Q(id__in=linked)

        vals = self._as_list(clause)
        if op in ("~", "!~"):
            s = self._expect_literal_str(vals[0], clause.field)
            matched = IssueRelease.objects.filter(
                workspace=self.workspace, kind=kind, version__name__icontains=s
            ).values("issue_id")
            return ~Q(id__in=matched) if op == "!~" else Q(id__in=matched)

        q = Q()
        for idx, v in enumerate(vals):
            s = self._expect_literal_str(v, clause.field)
            part = Q(version__name__iexact=s)
            uid = _parse_uuid(s)
            if uid:
                part = part | Q(version_id=uid)
            q = part if idx == 0 else (q | part)
        matched = IssueRelease.objects.filter(workspace=self.workspace, kind=kind).filter(q).values("issue_id")
        return ~Q(id__in=matched) if op in ("!=", "NOT IN") else Q(id__in=matched)

    def _compile_fix_version(self, clause: Clause, op: str) -> Q:
        return self._compile_version(clause, op, IssueRelease.FIX)

    def _compile_affected_version(self, clause: Clause, op: str) -> Q:
        return self._compile_version(clause, op, IssueRelease.AFFECTS)

    def _compile_component(self, clause: Clause, op: str) -> Q:
        empty = self._is_empty_op(clause)
        if empty is not None:
            linked = IssueComponent.objects.filter(workspace=self.workspace).values("issue_id")
            return ~Q(id__in=linked) if empty else Q(id__in=linked)

        vals = self._as_list(clause)
        if op in ("~", "!~"):
            s = self._expect_literal_str(vals[0], clause.field)
            matched = IssueComponent.objects.filter(
                workspace=self.workspace, component__name__icontains=s
            ).values("issue_id")
            return ~Q(id__in=matched) if op == "!~" else Q(id__in=matched)

        q = Q()
        for idx, v in enumerate(vals):
            s = self._expect_literal_str(v, clause.field)
            part = Q(component__name__iexact=s)
            uid = _parse_uuid(s)
            if uid:
                part = part | Q(component_id=uid)
            q = part if idx == 0 else (q | part)
        matched = IssueComponent.objects.filter(workspace=self.workspace).filter(q).values("issue_id")
        return ~Q(id__in=matched) if op in ("!=", "NOT IN") else Q(id__in=matched)

    # --- Resolution ---

    def _compile_resolution(self, clause: Clause, op: str) -> Q:
        empty = self._is_empty_op(clause)
        if empty is not None:
            return UNRESOLVED_Q if empty else ~UNRESOLVED_Q

        vals = self._as_list(clause)
        if op in ("~", "!~"):
            s = self._expect_literal_str(vals[0], clause.field)
            if s.strip().lower() == "unresolved":
                return UNRESOLVED_Q if op == "~" else ~UNRESOLVED_Q
            if op == "~":
                return Q(wi_extra__resolution__icontains=s)
            return UNRESOLVED_Q | ~Q(wi_extra__resolution__icontains=s)

        parts = []
        for v in vals:
            if isinstance(v, EmptyValue):
                parts.append(UNRESOLVED_Q)
                continue
            s = self._expect_literal_str(v, clause.field).strip()
            if s.lower() == "unresolved" or s == "":
                parts.append(UNRESOLVED_Q)
            else:
                parts.append(Q(wi_extra__resolution__iexact=s))
        combined = parts[0]
        for p in parts[1:]:
            combined = combined | p
        if op in ("!=", "NOT IN"):
            # Note: if Unresolved was in the negated set, ~combined naturally excludes it
            has_unresolved = any(
                isinstance(v, EmptyValue) or self._expect_literal_str(v, clause.field).strip().lower() == "unresolved"
                for v in vals
            )
            if has_unresolved:
                return ~combined
            return UNRESOLVED_Q | ~combined
        return combined

    # --- Estimate / Story Points ---

    def _workspace_estimate_points(self):
        if self._estimate_points_cache is None:
            self._estimate_points_cache = list(
                EstimatePoint.objects.filter(
                    workspace=self.workspace, project_id__in=self.visible_project_ids
                ).values_list("id", "value")
            )
        return self._estimate_points_cache

    def _compile_estimate(self, clause: Clause, op: str) -> Q:
        empty = self._is_empty_op(clause)
        if empty is not None:
            e_q = Q(estimate_point__isnull=True) & Q(point__isnull=True)
            return e_q if empty else (Q(estimate_point__isnull=False) | Q(point__isnull=False))

        vals = self._as_list(clause)
        if op in (">", ">=", "<", "<="):
            raw = self._expect_literal_str(vals[0], clause.field)
            num = _parse_float(raw)
            if num is None:
                raise JqlError(f"Expected numeric value for '{clause.field}', got '{raw}'.", vals[0].pos)
            cmp_fn = {
                ">": lambda x: x > num,
                ">=": lambda x: x >= num,
                "<": lambda x: x < num,
                "<=": lambda x: x <= num,
            }[op]
            ep_ids = [
                ep_id
                for ep_id, ep_val in self._workspace_estimate_points()
                if (parsed := _parse_float(ep_val)) is not None and cmp_fn(parsed)
            ]
            lookup = {">": "gt", ">=": "gte", "<": "lt", "<=": "lte"}[op]
            q = Q(**{f"point__{lookup}": num})
            if ep_ids:
                q = q | Q(estimate_point_id__in=ep_ids)
            return q

        parts = []
        for v in vals:
            raw = self._expect_literal_str(v, clause.field).strip()
            num = _parse_float(raw)
            if num is None:
                raise JqlError(f"Expected numeric value for '{clause.field}', got '{raw}'.", v.pos)
            ep_ids = [
                ep_id
                for ep_id, ep_val in self._workspace_estimate_points()
                if ep_val.strip().lower() == raw.lower()
                or ((parsed := _parse_float(ep_val)) is not None and parsed == num)
            ]
            p = Q(estimate_point__value__iexact=raw)
            if ep_ids:
                p = p | Q(estimate_point_id__in=ep_ids)
            if num.is_integer():
                p = p | Q(point=int(num))
            parts.append(p)
        combined = parts[0]
        for p in parts[1:]:
            combined = combined | p
        if op in ("!=", "NOT IN"):
            return (Q(estimate_point__isnull=True) & Q(point__isnull=True)) | ~combined
        return combined

    # --- Dates & Date functions ---

    def _parse_int_or_delta_arg(self, fn: FunctionCall, unit: str) -> int | timedelta:
        if not fn.args:
            return 0
        if len(fn.args) > 1:
            raise JqlError(f"Function '{fn.name}()' accepts at most 1 argument at position {fn.pos}.", fn.pos)
        raw = fn.args[0].value.strip()
        try:
            return int(raw)
        except ValueError:
            delta = _delta_from_rel(raw)
            if delta is not None:
                return delta
            raise JqlError(f"Invalid offset '{raw}' in '{fn.name}()' at position {fn.args[0].pos}.", fn.args[0].pos)

    def _resolve_date(self, val: ValueNode, field_name: str) -> ResolvedDate:
        local_now = timezone.localtime(self.now, self.tz)

        if isinstance(val, FunctionCall):
            fn = val.name.lower()
            if fn == "now":
                if val.args:
                    raise JqlError(f"Function 'now()' takes no arguments at position {val.pos}.", val.pos)
                return ResolvedDate(self.now, is_date_only=False)

            if fn in ("startofday", "endofday"):
                offset = self._parse_int_or_delta_arg(val, "d")
                base = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
                if isinstance(offset, int):
                    base = base + timedelta(days=offset)
                else:
                    base = base + offset
                if fn == "endofday":
                    base = base.replace(hour=23, minute=59, second=59, microsecond=999999)
                return ResolvedDate(base, is_date_only=False)

            if fn == "startofweek":
                offset = self._parse_int_or_delta_arg(val, "w")
                monday = (local_now - timedelta(days=local_now.weekday())).replace(
                    hour=0, minute=0, second=0, microsecond=0
                )
                if isinstance(offset, int):
                    monday = monday + timedelta(weeks=offset)
                else:
                    monday = monday + offset
                return ResolvedDate(monday, is_date_only=False)

            if fn == "startofmonth":
                offset = self._parse_int_or_delta_arg(val, "mo")
                if isinstance(offset, timedelta):
                    res = local_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0) + offset
                else:
                    total_months = local_now.year * 12 + (local_now.month - 1) + offset
                    year, month_idx = divmod(total_months, 12)
                    res = local_now.replace(
                        year=year, month=month_idx + 1, day=1, hour=0, minute=0, second=0, microsecond=0
                    )
                return ResolvedDate(res, is_date_only=False)

            raise JqlError(f"Unknown or invalid date function '{val.name}()' at position {val.pos}.", val.pos)

        raw = self._expect_literal_str(val, field_name).strip()
        delta = _delta_from_rel(raw)
        if delta is not None:
            return ResolvedDate(self.now + delta, is_date_only=False)

        normalized = raw.replace("/", "-")
        d = parse_date(normalized)
        if d is not None:
            start_dt = timezone.make_aware(datetime.combine(d, time.min), self.tz)
            return ResolvedDate(start_dt, is_date_only=True)

        dt = parse_datetime(normalized)
        if dt is not None:
            if timezone.is_naive(dt):
                dt = timezone.make_aware(dt, self.tz)
            return ResolvedDate(dt, is_date_only=False)

        raise JqlError(f"Invalid date '{raw}' for field '{field_name}' at position {val.pos}.", val.pos)

    def _compile_datetime_field(self, clause: Clause, op: str, attr: str, nullable: bool = False) -> Q:
        empty = self._is_empty_op(clause)
        if empty is not None:
            if not nullable:
                return Q(pk__in=[]) if empty else Q()
            return Q(**{f"{attr}__isnull": True}) if empty else Q(**{f"{attr}__isnull": False})

        def single_q(resolved: ResolvedDate, single_op: str) -> Q:
            if resolved.is_date_only:
                day_start = resolved.dt
                day_end = day_start.replace(hour=23, minute=59, second=59, microsecond=999999)
                if single_op == "=":
                    return Q(**{f"{attr}__gte": day_start, f"{attr}__lte": day_end})
                if single_op == "!=":
                    q = Q(**{f"{attr}__lt": day_start}) | Q(**{f"{attr}__gt": day_end})
                    return (Q(**{f"{attr}__isnull": True}) | q) if nullable else q
                if single_op == ">":
                    return Q(**{f"{attr}__gt": day_end})
                if single_op == ">=":
                    return Q(**{f"{attr}__gte": day_start})
                if single_op == "<":
                    return Q(**{f"{attr}__lt": day_start})
                if single_op == "<=":
                    return Q(**{f"{attr}__lte": day_end})
            else:
                lookup = {
                    "=": "exact",
                    "!=": "exact",
                    ">": "gt",
                    ">=": "gte",
                    "<": "lt",
                    "<=": "lte",
                }[single_op]
                q = Q(**{f"{attr}__{lookup}": resolved.dt})
                if single_op == "!=":
                    return (Q(**{f"{attr}__isnull": True}) | ~q) if nullable else ~q
                return q
            return Q()

        vals = self._as_list(clause)
        if op in ("IN", "NOT IN"):
            parts = [single_q(self._resolve_date(v, clause.field), "=") for v in vals]
            combined = parts[0]
            for p in parts[1:]:
                combined = combined | p
            if op == "NOT IN":
                return (Q(**{f"{attr}__isnull": True}) | ~combined) if nullable else ~combined
            return combined

        resolved = self._resolve_date(vals[0], clause.field)
        return single_q(resolved, op)

    def _compile_created(self, clause: Clause, op: str) -> Q:
        return self._compile_datetime_field(clause, op, "created_at", nullable=False)

    def _compile_updated(self, clause: Clause, op: str) -> Q:
        return self._compile_datetime_field(clause, op, "updated_at", nullable=False)

    def _compile_resolved(self, clause: Clause, op: str) -> Q:
        if op == "IS EMPTY" or (isinstance(clause.value, EmptyValue) and op == "="):
            return Q(wi_extra__isnull=True) | Q(wi_extra__resolved_at__isnull=True)
        if op == "IS NOT EMPTY" or (isinstance(clause.value, EmptyValue) and op == "!="):
            return Q(wi_extra__isnull=False) & Q(wi_extra__resolved_at__isnull=False)
        return self._compile_datetime_field(clause, op, "wi_extra__resolved_at", nullable=True)

    def _compile_due(self, clause: Clause, op: str) -> Q:
        empty = self._is_empty_op(clause)
        if empty is not None:
            return Q(target_date__isnull=True) if empty else Q(target_date__isnull=False)

        vals = self._as_list(clause)
        if op in ("IN", "NOT IN"):
            dates = [timezone.localtime(self._resolve_date(v, clause.field).dt, self.tz).date() for v in vals]
            q = Q(target_date__in=dates)
            return (Q(target_date__isnull=True) | ~q) if op == "NOT IN" else q

        target = timezone.localtime(self._resolve_date(vals[0], clause.field).dt, self.tz).date()
        if op == "!=":
            return Q(target_date__isnull=True) | ~Q(target_date=target)
        lookup = {"=": "exact", ">": "gt", ">=": "gte", "<": "lt", "<=": "lte"}[op]
        return Q(**{f"target_date__{lookup}": target})

    # --- ORDER BY ---

    def _apply_order_by(self, qs, items: tuple[OrderByItem, ...]):
        order_args: list[str] = []
        for item in items:
            desc = item.direction == "DESC"
            prefix = "-" if desc else ""
            f = item.canonical_field
            if f == "project":
                order_args.append(f"{prefix}project__identifier")
            elif f == "key":
                order_args.append(f"{prefix}project__identifier")
                order_args.append(f"{prefix}sequence_id")
            elif f == "summary":
                order_args.append(f"{prefix}name")
            elif f == "status":
                order_args.append(f"{prefix}state__name")
            elif f == "statusCategory":
                order_args.append(f"{prefix}state__group")
            elif f == "type":
                order_args.append(f"{prefix}type__name")
            elif f == "priority":
                qs = qs.annotate(
                    _jql_priority_rank=Case(
                        When(priority="urgent", then=Value(4)),
                        When(priority="high", then=Value(3)),
                        When(priority="medium", then=Value(2)),
                        When(priority="low", then=Value(1)),
                        default=Value(0),
                        output_field=IntegerField(),
                    )
                )
                order_args.append(f"{prefix}_jql_priority_rank")
            elif f == "resolution":
                order_args.append(f"{prefix}wi_extra__resolution")
            elif f == "created":
                order_args.append(f"{prefix}created_at")
            elif f == "updated":
                order_args.append(f"{prefix}updated_at")
            elif f == "resolved":
                order_args.append(f"{prefix}wi_extra__resolved_at")
            elif f == "due":
                order_args.append(f"{prefix}target_date")
            elif f == "assignee":
                qs = qs.annotate(
                    _jql_assignee=Subquery(
                        IssueAssignee.objects.filter(issue=OuterRef("pk"))
                        .order_by("created_at")
                        .values("assignee__display_name")[:1]
                    )
                )
                order_args.append(f"{prefix}_jql_assignee")
            elif f == "reporter":
                qs = qs.annotate(
                    _jql_reporter=Coalesce("wi_extra__reporter__display_name", "created_by__display_name")
                )
                order_args.append(f"{prefix}_jql_reporter")
            elif f == "creator":
                order_args.append(f"{prefix}created_by__display_name")
            elif f == "estimate":
                qs = qs.annotate(
                    _jql_estimate=Coalesce(
                        Cast(F("point"), FloatField()),
                        Cast(F("estimate_point__key"), FloatField()),
                        output_field=FloatField(),
                    )
                )
                order_args.append(f"{prefix}_jql_estimate")
        return qs, order_args


def compile_jql(
    jql_text: str,
    workspace,
    user,
    *,
    now=None,
    tz=None,
    visible_project_ids=None,
) -> CompiledJql:
    """Parse and compile a JQL string into a permission-scoped Issue QuerySet."""
    ast = parse_jql(jql_text)
    return _Compiler(
        workspace=workspace,
        user=user,
        now=now,
        tz=tz,
        visible_project_ids=visible_project_ids,
    ).compile(ast)
