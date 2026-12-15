# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Workflow API: read/replace a project's workflow, the allowed-moves map, and per-item transitions."""

# Django imports
from django.db import transaction

# Third party imports
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

# Module imports
from plane.authentication.session import BaseSessionAuthentication
from plane.db.models import Issue, ProjectMember, State, Workspace, WorkspaceMember
from plane.workflows import approvals
from plane.workflows.models import ApprovalRequest, Workflow, WorkflowTransition
from plane.roles import services as custom_roles
from plane.workflows.services import FIELDS, allowed_targets, transition_map

ADMIN, MEMBER = 20, 15
MAX_TRANSITIONS = 2000


def transition_payload(t):
    return {
        "id": str(t.id),
        "from_state_id": str(t.from_state_id) if t.from_state_id else None,
        "to_state_id": str(t.to_state_id),
        "name": t.name,
        "conditions": t.conditions or {},
        "validators": t.validators or {},
        "post_functions": t.post_functions or {},
        "approval": t.approval or {},
    }


def workflow_payload(project_id, workflow=None):
    workflow = workflow or Workflow.objects.filter(project_id=project_id).first()
    if workflow is None:
        return {
            "id": None,
            "project": str(project_id),
            "is_enabled": False,
            "allow_any_to_done": False,
            "allow_from_any_to_cancelled": True,
            "set_resolution_on_done": True,
            "transitions": [],
        }
    return {
        "id": str(workflow.id),
        "project": str(workflow.project_id),
        "is_enabled": workflow.is_enabled,
        "allow_any_to_done": workflow.allow_any_to_done,
        "allow_from_any_to_cancelled": workflow.allow_from_any_to_cancelled,
        "set_resolution_on_done": workflow.set_resolution_on_done,
        "transitions": [transition_payload(t) for t in workflow.transitions.all()],
    }


def clean_transition(raw, state_ids, index, project=None):
    """Validate one transition dict and return the model kwargs."""
    if not isinstance(raw, dict):
        raise ValidationError({"transitions": "Each transition must be an object."})
    from_id = raw.get("from_state_id") or None
    to_id = raw.get("to_state_id")
    if str(to_id) not in state_ids or (from_id is not None and str(from_id) not in state_ids):
        raise ValidationError({"transitions": f"Transition {index + 1} uses a state outside this project."})
    if from_id is not None and str(from_id) == str(to_id):
        raise ValidationError({"transitions": f"Transition {index + 1} moves a state to itself."})

    conditions = raw.get("conditions") or {}
    validators = raw.get("validators") or {}
    post = raw.get("post_functions") or {}
    if not all(isinstance(x, dict) for x in (conditions, validators, post)):
        raise ValidationError({"transitions": f"Transition {index + 1} has malformed rules."})
    roles = conditions.get("roles") or []
    if not isinstance(roles, list) or any(r not in (5, 15, 20) for r in roles):
        raise ValidationError({"transitions": "Roles must be a list of 5, 15 or 20."})
    fields = validators.get("require_fields") or []
    if not isinstance(fields, list) or any(f not in FIELDS for f in fields):
        raise ValidationError({"transitions": f"Required fields must be among {', '.join(FIELDS)}."})
    resolution = post.get("set_resolution")
    if resolution is not None and (not isinstance(resolution, str) or len(resolution) > 64):
        raise ValidationError({"transitions": "Resolution must be text of at most 64 characters."})
    if post.get("assign_to_me") and post.get("clear_assignee"):
        raise ValidationError({"transitions": "A transition cannot both assign to me and clear the assignee."})
    approval = approvals.clean_config(raw.get("approval"))
    approvals.validate_config(approval, project)
    return {
        "from_state_id": from_id,
        "to_state_id": to_id,
        "approval": approval,
        "name": str(raw.get("name") or "")[:255],
        "conditions": {"roles": sorted(set(roles)), "only_assignee": bool(conditions.get("only_assignee"))},
        "validators": {
            "require_fields": [f for f in FIELDS if f in fields],
            "require_checklist_complete": bool(validators.get("require_checklist_complete")),
        },
        "post_functions": {
            "assign_to_me": bool(post.get("assign_to_me")),
            "clear_assignee": bool(post.get("clear_assignee")),
            "set_resolution": resolution or None,
        },
    }


def replace_transitions(workflow, project, rows):
    WorkflowTransition.objects.filter(workflow=workflow).delete(soft=False)
    WorkflowTransition.objects.bulk_create(
        [
            WorkflowTransition(
                workflow=workflow,
                project_id=project.id,
                workspace_id=project.workspace_id,
                sort_order=65535 + i * 1000,
                **row,
            )
            for i, row in enumerate(rows)
        ]
    )


class BaseWorkflowView(APIView):
    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def project_member(self, slug, project_id, min_role=MEMBER):
        """Non-members and guests get a 404; members below ``min_role`` get a 403."""
        workspace = Workspace.objects.filter(slug=slug).first()
        if workspace is None or not WorkspaceMember.objects.filter(
            workspace=workspace, member=self.request.user, is_active=True
        ).exists():
            raise NotFound()
        member = ProjectMember.objects.filter(
            workspace=workspace, project_id=project_id, member=self.request.user, is_active=True, role__gte=MEMBER
        ).select_related("project").first()
        if member is None:
            raise NotFound()
        if member.role < min_role and not custom_roles.holds_custom(self.request.user, project_id, "manage_project_settings"):
            raise PermissionDenied("Only project admins can change the workflow.")
        return member.project


class ProjectWorkflowView(BaseWorkflowView):
    def get(self, request, slug, project_id):
        project = self.project_member(slug, project_id)
        return Response(workflow_payload(project.id))

    def put(self, request, slug, project_id):
        project = self.project_member(slug, project_id, ADMIN)
        data = request.data
        transitions = data.get("transitions", [])
        if not isinstance(transitions, list) or len(transitions) > MAX_TRANSITIONS:
            raise ValidationError({"transitions": "Send a list of transitions."})
        state_ids = {str(s) for s in State.objects.filter(project_id=project.id).values_list("id", flat=True)}
        rows = [clean_transition(raw, state_ids, i, project) for i, raw in enumerate(transitions)]
        with transaction.atomic():
            workflow = Workflow.objects.filter(project_id=project.id).first() or Workflow(
                project=project, workspace_id=project.workspace_id
            )
            for key in ("is_enabled", "allow_any_to_done", "allow_from_any_to_cancelled", "set_resolution_on_done"):
                if key in data:
                    setattr(workflow, key, bool(data[key]))
            workflow.save()
            replace_transitions(workflow, project, rows)
        return Response(workflow_payload(project.id, workflow))


class TransitionMapView(BaseWorkflowView):
    def get(self, request, slug, project_id):
        project = self.project_member(slug, project_id)
        return Response(transition_map(project.id, request.user))


class IssueTransitionsView(BaseWorkflowView):
    def get(self, request, slug, project_id, issue_id):
        project = self.project_member(slug, project_id)
        issue = Issue.issue_objects.filter(id=issue_id, project_id=project.id).first()
        if issue is None:
            raise NotFound()
        return Response(allowed_targets(issue, request.user))


class GenerateDefaultView(BaseWorkflowView):
    def post(self, request, slug, project_id):
        from plane.workflows.defaults import default_transitions

        project = self.project_member(slug, project_id, ADMIN)
        states = list(State.objects.filter(project_id=project.id).order_by("sequence", "name"))
        if not states:
            raise ValidationError({"detail": "This project has no states."})
        rows = default_transitions(states)
        with transaction.atomic():
            workflow = Workflow.objects.filter(project_id=project.id).first() or Workflow(
                project=project, workspace_id=project.workspace_id
            )
            workflow.allow_any_to_done = False
            workflow.allow_from_any_to_cancelled = True
            workflow.set_resolution_on_done = True
            if request.data.get("enable"):
                workflow.is_enabled = True
            workflow.save()
            replace_transitions(workflow, project, rows)
        return Response(workflow_payload(project.id, workflow), status=status.HTTP_201_CREATED)


class IssueApprovalView(BaseWorkflowView):
    """The item's open approval request (or null): used for the banner on the item."""

    def get(self, request, slug, project_id, issue_id):
        project = self.project_member(slug, project_id)
        issue = Issue.issue_objects.filter(id=issue_id, project_id=project.id).first()
        if issue is None:
            raise NotFound()
        pending = approvals.pending_for(issue.id)
        return Response(approvals.request_payload(pending, request.user) if pending else None)


class ApprovalDecisionView(BaseWorkflowView):
    """POST {"approve": bool, "reason": str} on the item's open request."""

    def post(self, request, slug, project_id, issue_id):
        project = self.project_member(slug, project_id)
        issue = Issue.issue_objects.select_related("project").filter(id=issue_id, project_id=project.id).first()
        if issue is None:
            raise NotFound()
        pending = approvals.pending_for(issue.id)
        if pending is None:
            raise NotFound("Nothing is waiting for approval.")
        approve = request.data.get("approve")
        if not isinstance(approve, bool):
            raise ValidationError({"approve": "Send true to approve or false to reject."})
        decided = approvals.decide(pending, request.user, approve, request.data.get("reason"))
        return Response(approvals.request_payload(decided, request.user))

    def delete(self, request, slug, project_id, issue_id):
        """Cancel the request (the person who asked, or a project admin)."""
        project = self.project_member(slug, project_id)
        issue = Issue.issue_objects.filter(id=issue_id, project_id=project.id).first()
        if issue is None:
            raise NotFound()
        approvals.cancel_pending(issue, request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MyApprovalsView(BaseWorkflowView):
    """Requests in this project that wait for the signed-in person."""

    def get(self, request, slug, project_id):
        project = self.project_member(slug, project_id)
        rows = ApprovalRequest.objects.filter(
            project=project, status=ApprovalRequest.PENDING, approver_ids__contains=[str(request.user.id)]
        ).select_related("issue", "to_state", "requested_by")
        return Response(
            [
                {**approvals.request_payload(r, request.user), "issue_name": r.issue.name,
                 "issue_key": f"{project.identifier}-{r.issue.sequence_id}"}
                for r in rows
            ]
        )
