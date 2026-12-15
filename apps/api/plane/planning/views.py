# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Planning API: dependency overlay and rescheduling, milestones, baselines, workload and a workspace timeline."""

import json
from datetime import timedelta

from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from plane.app.serializers import IssueRelationSerializer
from plane.authentication.session import BaseSessionAuthentication
from plane.bgtasks.issue_activities_task import issue_activity
from plane.db.models import CycleIssue, Issue, IssueAssignee, IssueRelation, ProjectMember
from plane.planning import scheduling
from plane.planning.models import Baseline, BaselineItem, DependencyLag, MilestoneFlag
from plane.utils.host import base_host

GUEST = 5
MEMBER = 15
DONE_GROUPS = ("completed", "cancelled")
MAX_LAG = 365


def _iso(value):
    return value.isoformat() if value else None


class BasePlanningView(APIView):
    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def project_member(self, slug, project_id, write=False):
        member = (
            ProjectMember.objects.filter(
                project_id=project_id,
                workspace__slug=slug,
                member=self.request.user,
                is_active=True,
                role__gte=MEMBER if write else GUEST,
                project__archived_at__isnull=True,
            )
            .select_related("project", "workspace")
            .first()
        )
        if member is None:
            raise NotFound()
        return member.workspace, member.project

    # -- shared data loading -------------------------------------------------
    def load(self, project):
        """items {id: (start, target, done)}, edges [(pred, succ, lag)] and relation rows for one project."""
        rows = Issue.issue_objects.filter(project=project).values_list(
            "id", "start_date", "target_date", "state__group"
        )
        items = {str(i): (s, t, g in DONE_GROUPS) for i, s, t, g in rows}
        relations = []
        lags = {
            str(r): lag
            for r, lag in DependencyLag.objects.filter(project=project).values_list("relation_id", "lag_days")
        }
        for rel in IssueRelation.objects.filter(project=project, relation_type="blocked_by"):
            succ, pred = str(rel.issue_id), str(rel.related_issue_id)
            if succ in items and pred in items:
                relations.append({"id": str(rel.id), "predecessor": pred, "successor": succ, "lag_days": lags.get(str(rel.id), 0)})
        edges = [(r["predecessor"], r["successor"], r["lag_days"]) for r in relations]
        return items, edges, relations

    def moves_payload(self, project, items, moved):
        return [
            {
                "id": i,
                "start_date": _iso(start),
                "target_date": _iso(target),
                "previous_start_date": _iso(items[i][0]),
                "previous_target_date": _iso(items[i][1]),
            }
            for i, (start, target) in moved.items()
        ]


class OverlayView(BasePlanningView):
    def get(self, request, slug, project_id):
        _, project = self.project_member(slug, project_id)
        items, edges, relations = self.load(project)
        milestones = [str(i) for i in MilestoneFlag.objects.filter(project=project).values_list("issue_id", flat=True)]
        critical = scheduling.critical_path(items, edges)
        return Response({"relations": relations, "milestones": milestones, "critical": sorted(critical)})


class CascadeView(BasePlanningView):
    """What would move if these items' dates changed? Read-only: the web app applies the result with its own undo."""

    def post(self, request, slug, project_id):
        _, project = self.project_member(slug, project_id, write=True)
        ids = request.data.get("ids") or []
        if not isinstance(ids, list):
            raise ValidationError({"ids": "Expected a list"})
        items, edges, _ = self.load(project)
        moved = scheduling.cascade(items, edges, [str(i) for i in ids if str(i) in items])
        return Response({"moves": self.moves_payload(project, items, moved)})


def _lag(value):
    try:
        lag = int(value or 0)
    except (TypeError, ValueError):
        raise ValidationError({"lag_days": "Must be a whole number"})
    if abs(lag) > MAX_LAG:
        raise ValidationError({"lag_days": f"Must be within {MAX_LAG} days"})
    return lag


class DependencyListView(BasePlanningView):
    @transaction.atomic
    def post(self, request, slug, project_id):
        workspace, project = self.project_member(slug, project_id, write=True)
        pred, succ = str(request.data.get("predecessor", "")), str(request.data.get("successor", ""))
        lag = _lag(request.data.get("lag_days"))
        items, edges, relations = self.load(project)
        if pred not in items or succ not in items:
            raise ValidationError({"detail": "Both items must be in this project"})
        if pred == succ:
            raise ValidationError({"detail": "An item cannot depend on itself"})
        existing = next((r for r in relations if r["predecessor"] == pred and r["successor"] == succ), None)
        if existing is None and scheduling.would_create_cycle(edges, pred, succ):
            raise ValidationError({"detail": "That would create a circular dependency"})
        if existing is None:
            if IssueRelation.objects.filter(
                issue_id__in=(pred, succ), related_issue_id__in=(pred, succ), project=project
            ).exists():
                raise ValidationError({"detail": "These items are already related; remove that link first"})
            rel = IssueRelation.objects.create(
                issue_id=succ,
                related_issue_id=pred,
                relation_type="blocked_by",
                project=project,
                workspace=workspace,
                created_by=request.user,
                updated_by=request.user,
            )
            issue_activity.delay(
                type="issue_relation.activity.created",
                requested_data=json.dumps({"relation_type": "blocked_by", "issues": [pred]}, cls=DjangoJSONEncoder),
                actor_id=str(request.user.id),
                issue_id=succ,
                project_id=str(project.id),
                current_instance=None,
                epoch=int(timezone.now().timestamp()),
                notification=True,
                origin=base_host(request=request, is_app=True),
            )
        else:
            rel = IssueRelation.objects.get(pk=existing["id"])
        if lag:
            DependencyLag.objects.update_or_create(
                relation=rel, defaults={"lag_days": lag, "project": project, "workspace": workspace}
            )
        items, edges, relations = self.load(project)
        moved = scheduling.cascade(items, edges, [pred])
        # `items` above is the state before anything moves, which is what undo needs
        return Response(
            {
                "relation": next(r for r in relations if r["id"] == str(rel.id)),
                "moves": self.moves_payload(project, items, moved),
            },
            status=status.HTTP_201_CREATED,
        )


class DependencyDetailView(BasePlanningView):
    def _relation(self, project, relation_id):
        rel = IssueRelation.objects.filter(pk=relation_id, project=project, relation_type="blocked_by").first()
        if rel is None:
            raise NotFound()
        return rel

    @transaction.atomic
    def patch(self, request, slug, project_id, relation_id):
        workspace, project = self.project_member(slug, project_id, write=True)
        rel = self._relation(project, relation_id)
        lag = _lag(request.data.get("lag_days"))
        DependencyLag.objects.update_or_create(
            relation=rel, defaults={"lag_days": lag, "project": project, "workspace": workspace}
        )
        items, edges, _ = self.load(project)
        moved = scheduling.cascade(items, edges, [str(rel.related_issue_id)])
        return Response({"lag_days": lag, "moves": self.moves_payload(project, items, moved)})

    @transaction.atomic
    def delete(self, request, slug, project_id, relation_id):
        _, project = self.project_member(slug, project_id, write=True)
        rel = self._relation(project, relation_id)
        current = json.dumps(IssueRelationSerializer(rel).data, cls=DjangoJSONEncoder)
        pred, succ = str(rel.related_issue_id), str(rel.issue_id)
        DependencyLag.objects.filter(relation=rel).delete()
        rel.delete()
        issue_activity.delay(
            type="issue_relation.activity.deleted",
            requested_data=json.dumps({"related_issue": pred}, cls=DjangoJSONEncoder),
            actor_id=str(request.user.id),
            issue_id=succ,
            project_id=str(project.id),
            current_instance=current,
            epoch=int(timezone.now().timestamp()),
            notification=True,
            origin=base_host(request=request, is_app=True),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class MilestoneView(BasePlanningView):
    def _issue(self, project, issue_id):
        issue = Issue.issue_objects.filter(pk=issue_id, project=project).first()
        if issue is None:
            raise NotFound()
        return issue

    def put(self, request, slug, project_id, issue_id):
        workspace, project = self.project_member(slug, project_id, write=True)
        issue = self._issue(project, issue_id)
        MilestoneFlag.objects.get_or_create(issue=issue, defaults={"project": project, "workspace": workspace})
        return Response({"issue": str(issue.id), "is_milestone": True})

    def delete(self, request, slug, project_id, issue_id):
        _, project = self.project_member(slug, project_id, write=True)
        issue = self._issue(project, issue_id)
        for flag in MilestoneFlag.objects.filter(issue=issue):
            flag.delete()
        return Response({"issue": str(issue.id), "is_milestone": False})


def _baseline_payload(b, count=None):
    return {
        "id": str(b.id),
        "name": b.name,
        "cycle": str(b.cycle_id) if b.cycle_id else None,
        "created_at": b.created_at.isoformat(),
        "created_by": str(b.created_by_id) if b.created_by_id else None,
        "item_count": count if count is not None else b.items.count(),
    }


class BaselineListView(BasePlanningView):
    def get(self, request, slug, project_id):
        _, project = self.project_member(slug, project_id)
        qs = Baseline.objects.filter(project=project)
        cycle_id = request.query_params.get("cycle_id")
        if cycle_id:
            qs = qs.filter(cycle_id=cycle_id)
        elif request.query_params.get("scope") == "project":
            qs = qs.filter(cycle__isnull=True)
        return Response({"results": [_baseline_payload(b) for b in qs]})

    @transaction.atomic
    def post(self, request, slug, project_id):
        workspace, project = self.project_member(slug, project_id, write=True)
        name = str(request.data.get("name", "")).strip()
        if not name or len(name) > 255:
            raise ValidationError({"name": "A name of up to 255 characters is required"})
        cycle_id = request.data.get("cycle_id") or None
        issues = Issue.issue_objects.filter(project=project)
        if cycle_id:
            ids = CycleIssue.objects.filter(cycle_id=cycle_id, project=project).values_list("issue_id", flat=True)
            if not ids:
                raise ValidationError({"cycle_id": "That cycle has no items to snapshot"})
            issues = issues.filter(pk__in=ids)
        baseline = Baseline.objects.create(
            name=name, project=project, workspace=workspace, cycle_id=cycle_id, created_by=request.user
        )
        rows = [
            BaselineItem(
                baseline=baseline, issue_id=i, start_date=s, target_date=t, project_id=project.id, workspace_id=workspace.id
            )
            for i, s, t in issues.values_list("id", "start_date", "target_date")
            if s or t
        ]
        BaselineItem.objects.bulk_create(rows)
        return Response(_baseline_payload(baseline, len(rows)), status=status.HTTP_201_CREATED)


def slip_days(base, now):
    return (now - base).days if base and now else None


class BaselineDetailView(BasePlanningView):
    def _baseline(self, project, baseline_id):
        b = Baseline.objects.filter(pk=baseline_id, project=project).first()
        if b is None:
            raise NotFound()
        return b

    def get(self, request, slug, project_id, baseline_id):
        _, project = self.project_member(slug, project_id)
        baseline = self._baseline(project, baseline_id)
        current = {
            i: (s, t)
            for i, s, t in Issue.issue_objects.filter(project=project).values_list("id", "start_date", "target_date")
        }
        results, late, early = [], 0, 0
        worst = 0
        for item in baseline.items.all():
            now_start, now_target = current.get(item.issue_id, (None, None))
            finish_slip = slip_days(item.target_date, now_target)
            if finish_slip and finish_slip > 0:
                late += 1
                worst = max(worst, finish_slip)
            elif finish_slip and finish_slip < 0:
                early += 1
            results.append(
                {
                    "issue": str(item.issue_id),
                    "baseline_start_date": _iso(item.start_date),
                    "baseline_target_date": _iso(item.target_date),
                    "start_date": _iso(now_start),
                    "target_date": _iso(now_target),
                    "start_slip_days": slip_days(item.start_date, now_start),
                    "finish_slip_days": finish_slip,
                }
            )
        data = _baseline_payload(baseline, len(results))
        data["items"] = results
        data["summary"] = {"late": late, "early": early, "on_track": len(results) - late - early, "worst_slip_days": worst}
        return Response(data)

    def delete(self, request, slug, project_id, baseline_id):
        _, project = self.project_member(slug, project_id, write=True)
        baseline = self._baseline(project, baseline_id)
        for item in baseline.items.all():
            item.delete()
        baseline.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def _visible_projects(request, slug, project_id=None):
    qs = ProjectMember.objects.filter(
        workspace__slug=slug,
        member=request.user,
        is_active=True,
        role__gte=GUEST,
        project__archived_at__isnull=True,
    )
    if project_id:
        qs = qs.filter(project_id=project_id)
    return qs


class WorkloadView(BasePlanningView):
    """People by weeks: estimated (remaining, else original) minutes of open items, spread over their dates."""

    def get(self, request, slug):
        today = timezone.localdate()
        raw_from = parse_date(request.query_params.get("from", "")) if request.query_params.get("from") else None
        start = (raw_from or today) - timedelta(days=(raw_from or today).weekday())
        try:
            weeks = max(1, min(26, int(request.query_params.get("weeks", 8))))
        except ValueError:
            raise ValidationError({"weeks": "Must be a whole number"})
        members = _visible_projects(request, slug, request.query_params.get("project_id"))
        # the workload of other people is staff-only: guests (customers) never see it
        members = members.filter(role__gte=MEMBER)
        project_ids = list(members.values_list("project_id", flat=True))
        end = start + timedelta(days=7 * weeks)
        issues = (
            Issue.issue_objects.filter(project_id__in=project_ids)
            .exclude(state__group__in=DONE_GROUPS)
            .select_related("time_estimate")
        )
        assignee_rows = IssueAssignee.objects.filter(issue__in=issues, deleted_at__isnull=True).values_list(
            "issue_id", "assignee_id"
        )
        by_issue = {}
        for issue_id, assignee_id in assignee_rows:
            by_issue.setdefault(issue_id, []).append(str(assignee_id))
        # Jira-like fallback: an item with no dates of its own counts over its sprint's dates
        sprint_dates = {
            issue_id: (cs, ce)
            for issue_id, cs, ce in CycleIssue.objects.filter(
                issue__in=issues, deleted_at__isnull=True, cycle__deleted_at__isnull=True
            ).values_list("issue_id", "cycle__start_date", "cycle__end_date")
            if cs and ce
        }
        people = {}
        unplanned = 0
        for issue in issues:
            est = getattr(issue, "time_estimate", None)
            minutes = (est.remaining_minutes if est and est.remaining_minutes is not None else None) or (
                est.original_minutes if est else None
            )
            if not minutes:
                continue
            d0, d1 = issue.start_date or issue.target_date, issue.target_date or issue.start_date
            if not d0 and issue.id in sprint_dates:
                d0, d1 = (d.date() if hasattr(d, "date") else d for d in sprint_dates[issue.id])
            owners = by_issue.get(issue.id) or ["unassigned"]
            if not d0:
                unplanned += minutes
                continue
            days = [d0 + timedelta(days=n) for n in range((d1 - d0).days + 1)]
            per_day = minutes / len(days) / len(owners)
            for owner in owners:
                row = people.setdefault(owner, [0.0] * weeks)
                for day in days:
                    idx = (day - start).days // 7
                    if 0 <= idx < weeks:
                        row[idx] += per_day
        return Response(
            {
                "from": start.isoformat(),
                "weeks": weeks,
                "week_starts": [(start + timedelta(days=7 * n)).isoformat() for n in range(weeks)],
                "people": [{"user": u, "minutes": [round(m) for m in row]} for u, row in people.items()],
                "unplanned_minutes": unplanned,
                "to": end.isoformat(),
            }
        )


class WorkspaceTimelineView(BasePlanningView):
    """Dated items from every project the user belongs to, for one cross-project timeline."""

    def get(self, request, slug):
        memberships = _visible_projects(request, slug).select_related("project")
        projects = {m.project_id: m.project for m in memberships}
        fields = ("id", "name", "sequence_id", "project_id", "start_date", "target_date", "state__group", "state__color")
        base = Issue.issue_objects.filter(project_id__in=projects.keys())
        rows = list(
            base.filter(start_date__isnull=False, target_date__isnull=False)
            .values(*fields)
            .order_by("project_id", "start_date")[:2000]
        )
        # Jira-like fallback: undated items in a dated sprint are drawn over the sprint's dates
        sprint_rows = (
            CycleIssue.objects.filter(
                issue__in=base.filter(start_date__isnull=True, target_date__isnull=True),
                deleted_at__isnull=True,
                cycle__deleted_at__isnull=True,
                cycle__start_date__isnull=False,
                cycle__end_date__isnull=False,
            )
            .values(*(f"issue__{f}" for f in fields), "cycle__start_date", "cycle__end_date")
            .order_by("issue__project_id", "issue_id", "-cycle__start_date")[: max(0, 4000 - len(rows))]
        )
        seen = set()
        for r in sprint_rows:
            # an item that moved between sprints keeps only its latest sprint
            if r["issue__id"] in seen:
                continue
            seen.add(r["issue__id"])
            row = {f: r[f"issue__{f}"] for f in fields}
            row["start_date"], row["target_date"] = r["cycle__start_date"], r["cycle__end_date"]
            row["from_sprint"] = True
            rows.append(row)

        def _day(value):
            return value.date() if hasattr(value, "date") else value

        rows.sort(key=lambda r: (str(r["project_id"]), _day(r["start_date"])))

        results = [
            {
                "id": str(r["id"]),
                "key": f"{projects[r['project_id']].identifier}-{r['sequence_id']}",
                "name": r["name"],
                "project": str(r["project_id"]),
                "start_date": _iso(_day(r["start_date"])),
                "target_date": _iso(_day(r["target_date"])),
                "state_group": r["state__group"],
                "color": r["state__color"],
                "from_sprint": r.get("from_sprint", False),
            }
            for r in rows
        ]
        return Response(
            {
                "projects": [
                    {"id": str(p.id), "name": p.name, "identifier": p.identifier} for p in projects.values()
                ],
                "results": results,
            }
        )
