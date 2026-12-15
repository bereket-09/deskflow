# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Automation API: rules per project, the run log, and a manual "run on this item" for testing."""

from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from plane.roles import services as custom_roles
from plane.authentication.session import BaseSessionAuthentication
from plane.automation import engine
from plane.automation.actions import validate_action
from plane.automation.models import SCHEDULED, TRIGGERS, AutomationRule, AutomationRun
from plane.db.models import Issue, ProjectMember

MEMBER, ADMIN = 15, 20
MAX_ACTIONS = 10
MAX_RULES = 100


def rule_payload(r):
    return {
        "id": str(r.id),
        "name": r.name,
        "description": r.description,
        "is_enabled": r.is_enabled,
        "trigger": r.trigger,
        "trigger_config": r.trigger_config,
        "jql": r.jql,
        "actions": r.actions,
        "run_count": r.run_count,
        "last_run_at": r.last_run_at.isoformat() if r.last_run_at else None,
        "actor": str(r.actor_id) if r.actor_id else None,
        "created_at": r.created_at.isoformat(),
    }


def run_payload(r):
    issue = r.issue
    return {
        "id": str(r.id),
        "rule": str(r.rule_id),
        "rule_name": r.rule.name,
        "issue": str(r.issue_id) if r.issue_id else None,
        "issue_key": f"{issue.project.identifier}-{issue.sequence_id}" if issue else None,
        "issue_name": issue.name if issue else None,
        "status": r.status,
        "message": r.message,
        "results": r.results,
        "depth": r.depth,
        "created_at": r.created_at.isoformat(),
    }


class Base(APIView):
    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def member(self, slug, project_id, min_role=MEMBER):
        member = (
            ProjectMember.objects.filter(
                project_id=project_id, project__workspace__slug=slug, member=self.request.user, is_active=True,
                project__archived_at__isnull=True,
            )
            .select_related("project", "project__workspace")
            .first()
        )
        if member is None or member.role < MEMBER:
            raise NotFound("Project not found.")
        if member.role < min_role and not custom_roles.holds_custom(self.request.user, project_id, "manage_project_settings"):
            raise PermissionDenied("Only project admins can change automation rules.")
        return member

    def get_rule(self, project, pk):
        rule = AutomationRule.objects.filter(project=project, pk=pk).first()
        if rule is None:
            raise NotFound("Rule not found.")
        return rule


def apply_payload(rule, data, project, partial):
    if not partial or "name" in data:
        name = str(data.get("name") or "").strip()
        if not name or len(name) > 255:
            raise ValidationError({"name": "A name of up to 255 characters is required."})
        rule.name = name
    if "description" in data:
        rule.description = str(data.get("description") or "")[:500]
    if "is_enabled" in data:
        rule.is_enabled = bool(data["is_enabled"])
    if not partial or "trigger" in data:
        if data.get("trigger") not in TRIGGERS:
            raise ValidationError({"trigger": f"Use one of: {', '.join(TRIGGERS)}."})
        rule.trigger = data["trigger"]
    if "trigger_config" in data:
        cfg = data["trigger_config"]
        if not isinstance(cfg, dict):
            raise ValidationError({"trigger_config": "Must be an object."})
        rule.trigger_config = cfg
    if rule.trigger == SCHEDULED:
        cfg = rule.trigger_config or {}
        if cfg.get("every", "day") not in ("hour", "day", "week"):
            raise ValidationError({"trigger_config": "every must be hour, day or week."})
        if not str(data.get("jql", rule.jql) or "").strip():
            raise ValidationError({"jql": "A scheduled rule needs a JQL query that picks its items."})
    if "jql" in data:
        jql = str(data.get("jql") or "").strip()
        if jql:
            from plane.jql.compiler import compile_jql

            try:
                compile_jql(jql, project.workspace, rule.actor or rule.created_by, visible_project_ids=[project.id])
            except Exception as exc:
                raise ValidationError({"jql": f"Invalid JQL: {str(exc)[:200]}"})
        rule.jql = jql
    if not partial or "actions" in data:
        actions = data.get("actions")
        if not isinstance(actions, list) or not actions or len(actions) > MAX_ACTIONS:
            raise ValidationError({"actions": f"Add between 1 and {MAX_ACTIONS} actions."})
        for a in actions:
            validate_action(a, project)
        rule.actions = actions


class RuleListView(Base):
    def get(self, request, slug, project_id):
        project = self.member(slug, project_id).project
        return Response([rule_payload(r) for r in AutomationRule.objects.filter(project=project)])

    def post(self, request, slug, project_id):
        project = self.member(slug, project_id, ADMIN).project
        if AutomationRule.objects.filter(project=project).count() >= MAX_RULES:
            raise ValidationError({"detail": f"At most {MAX_RULES} rules per project."})
        rule = AutomationRule(project=project, workspace=project.workspace, actor=request.user, created_by=request.user)
        apply_payload(rule, request.data, project, partial=False)
        rule.save()
        return Response(rule_payload(rule), status=status.HTTP_201_CREATED)


class RuleDetailView(Base):
    def get(self, request, slug, project_id, pk):
        project = self.member(slug, project_id).project
        return Response(rule_payload(self.get_rule(project, pk)))

    def patch(self, request, slug, project_id, pk):
        project = self.member(slug, project_id, ADMIN).project
        rule = self.get_rule(project, pk)
        apply_payload(rule, request.data, project, partial=True)
        rule.updated_by = request.user
        rule.save()
        return Response(rule_payload(rule))

    def delete(self, request, slug, project_id, pk):
        project = self.member(slug, project_id, ADMIN).project
        self.get_rule(project, pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class RuleRunView(Base):
    """Run a rule once on one item now, ignoring its trigger. For trying a rule out."""

    def post(self, request, slug, project_id, pk):
        project = self.member(slug, project_id, ADMIN).project
        rule = self.get_rule(project, pk)
        issue = (
            Issue.issue_objects.select_related("project", "workspace", "state")
            .filter(project=project, pk=request.data.get("issue_id"))
            .first()
        )
        if issue is None:
            raise NotFound("Work item not found.")
        events = engine.execute_rule(rule, issue)
        for event in events:
            engine.handle_event(event, 1, (str(rule.id),))
        latest = AutomationRun.objects.filter(rule=rule, issue=issue).select_related("rule", "issue__project").first()
        return Response(run_payload(latest))


class RunListView(Base):
    def get(self, request, slug, project_id):
        project = self.member(slug, project_id).project
        qs = AutomationRun.objects.filter(project=project).select_related("rule", "issue__project")
        if request.GET.get("rule"):
            qs = qs.filter(rule_id=request.GET["rule"])
        if request.GET.get("status") in ("success", "failed", "skipped"):
            qs = qs.filter(status=request.GET["status"])
        try:
            limit = min(int(request.GET.get("limit", 50)), 200)
            offset = max(int(request.GET.get("offset", 0)), 0)
        except ValueError:
            raise ValidationError({"limit": "Must be a number."})
        total = qs.count()
        return Response({"total": total, "results": [run_payload(r) for r in qs[offset : offset + limit]]})
