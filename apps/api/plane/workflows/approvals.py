# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Approvals in workflows: a transition can require N approvals before the item changes state."""

# Python imports
import json

# Django imports
from django.core.serializers.json import DjangoJSONEncoder
from django.db import IntegrityError, transaction
from django.utils import timezone

# Third party imports
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

# Module imports
from plane.db.models import Issue, Notification, ProjectMember, State
from plane.workflows.models import ApprovalDecision, ApprovalRequest

ADMIN, MEMBER = 20, 15
MAX_APPROVERS = 50


def config_of(transition):
    """The approval settings of a transition when approval is required, else None."""
    cfg = (getattr(transition, "approval", None) or {}) if transition is not None else {}
    return cfg if cfg.get("required") else None


def clean_config(raw):
    """Validate the approval part of a transition from the settings editor."""
    raw = raw or {}
    if not isinstance(raw, dict):
        raise ValidationError({"transitions": "Approval settings must be an object."})
    if not raw.get("required"):
        return {}
    users = raw.get("user_ids") or []
    roles = raw.get("role_ids") or []
    if not isinstance(users, list) or not isinstance(roles, list) or len(users) > MAX_APPROVERS or len(roles) > MAX_APPROVERS:
        raise ValidationError({"transitions": "Approvers must be lists of ids."})
    admins = bool(raw.get("admins"))
    if not (users or roles or admins):
        raise ValidationError({"transitions": "Pick at least one approver: people, a role, or project admins."})
    try:
        count = int(1 if raw.get("count") in (None, "") else raw.get("count"))
    except (TypeError, ValueError):
        count = 0
    if not 1 <= count <= 20:
        raise ValidationError({"transitions": "The number of approvals needed must be between 1 and 20."})
    return {"required": True, "user_ids": [str(u) for u in users], "role_ids": [str(r) for r in roles], "admins": admins, "count": count}


def validate_config(config, project):
    """Approvers must belong to the project; roles must exist in the workspace."""
    if not config:
        return
    from plane.roles.models import Role

    ids = config["user_ids"]
    if ids:
        found = ProjectMember.objects.filter(project=project, member_id__in=ids, is_active=True, role__gte=MEMBER).count()
        if found != len(set(ids)):
            raise ValidationError({"transitions": "Every approver must be a member of this project."})
    roles = config["role_ids"]
    if roles and Role.objects.filter(workspace_id=project.workspace_id, pk__in=roles).count() != len(set(roles)):
        raise ValidationError({"transitions": "Unknown approver role."})


def resolve_approvers(project_id, config):
    """The ids (strings) of everyone who may approve under this configuration right now."""
    from plane.roles.models import RoleAssignment

    ids = set()
    active = ProjectMember.objects.filter(project_id=project_id, is_active=True, role__gte=MEMBER)
    if config.get("user_ids"):
        ids |= {str(m) for m in active.filter(member_id__in=config["user_ids"]).values_list("member_id", flat=True)}
    if config.get("admins"):
        ids |= {str(m) for m in active.filter(role=ADMIN).values_list("member_id", flat=True)}
    if config.get("role_ids"):
        member_ids = RoleAssignment.objects.filter(project_id=project_id, role_id__in=config["role_ids"]).values_list(
            "member_id", flat=True
        )
        ids |= {str(m) for m in active.filter(member_id__in=list(member_ids)).values_list("member_id", flat=True)}
    return ids


def pending_for(issue_id):
    return ApprovalRequest.objects.filter(issue_id=issue_id, status=ApprovalRequest.PENDING).first()


def _user_label(user):
    return (user.display_name or user.email) if user else "Someone"


def _record(issue, actor, comment, new=""):
    from plane.workitems.activity import record_activity

    return record_activity(issue, actor, "approval", "", new, verb="updated", comment=comment)


def _notify(request, receivers, sender_tag, title, actor):
    issue = request.issue
    issue_data = {
        "id": str(issue.id), "name": issue.name, "identifier": issue.project.identifier, "sequence_id": issue.sequence_id,
        "state_name": issue.state.name if issue.state_id else "", "state_group": issue.state.group if issue.state_id else "",
    }
    activity = {
        "id": None, "verb": "updated", "field": "workflow", "actor": str(actor.id) if actor else None,
        "new_value": request.to_state.name, "old_value": "", "issue_comment": "", "old_identifier": None,
        "new_identifier": str(request.to_state_id), "activity_time": timezone.now().isoformat(),
    }
    Notification.objects.bulk_create(
        [
            Notification(
                workspace_id=issue.workspace_id, project_id=issue.project_id, sender=f"in_app:issue_activities:{sender_tag}",
                triggered_by=actor, receiver_id=r, entity_identifier=issue.id, entity_name="issue", title=title,
                data={"issue": issue_data, "issue_activity": activity},
            )
            for r in receivers
        ]
    )


def request_approval(issue, transition, to_state, user):
    """Create (or reuse) the pending request for moving issue to to_state. Returns the request."""
    cfg = config_of(transition)
    approvers = resolve_approvers(issue.project_id, cfg)
    if not approvers:
        raise ValidationError({"state_id": f"Moving to {to_state.name} needs approval, but nobody can approve it right now."})
    existing = pending_for(issue.id)
    if existing is not None:
        if existing.to_state_id == to_state.id:
            return existing
        existing.status = ApprovalRequest.CANCELLED
        existing.decided_at = timezone.now()
        existing.save(update_fields=["status", "decided_at", "updated_at"])
    with transaction.atomic():
        try:
            request = ApprovalRequest.objects.create(
                issue=issue, transition=transition, from_state_id=issue.state_id, to_state=to_state, requested_by=user,
                required_count=min(int(cfg.get("count") or 1), len(approvers)), approver_ids=sorted(approvers),
                project_id=issue.project_id, workspace_id=issue.workspace_id,
            )
        except IntegrityError:
            return pending_for(issue.id)
    _record(issue, user, f"asked for approval to move this to {to_state.name}", to_state.name)
    receivers = [a for a in approvers if a != str(user.id)] or list(approvers)
    _notify(request, receivers, "approval", f"asked for your approval to move this to {to_state.name}", user)
    return request


def can_decide(user, request):
    return str(user.id) in {str(a) for a in request.approver_ids} and ProjectMember.objects.filter(
        project_id=request.project_id, member=user, is_active=True, role__gte=MEMBER
    ).exists()


def request_payload(request, user=None):
    decisions = list(request.decisions.select_related("user"))
    done = {d.user_id for d in decisions}
    return {
        "id": str(request.id),
        "issue": str(request.issue_id),
        "status": request.status,
        "from_state_id": str(request.from_state_id) if request.from_state_id else None,
        "to_state_id": str(request.to_state_id),
        "to_state_name": request.to_state.name,
        "requested_by": str(request.requested_by_id) if request.requested_by_id else None,
        "requested_by_name": _user_label(request.requested_by),
        "required_count": request.required_count,
        "approved_count": sum(1 for d in decisions if d.approved),
        "approver_ids": [str(a) for a in request.approver_ids],
        "reason": request.reason,
        "created_at": request.created_at.isoformat(),
        "decisions": [
            {"user": str(d.user_id), "name": _user_label(d.user), "approved": d.approved, "reason": d.reason}
            for d in decisions
        ],
        "can_decide": bool(
            user is not None and request.status == ApprovalRequest.PENDING and can_decide(user, request) and user.id not in done
        ),
    }


def _apply_move(request, actor):
    """Move the item after the last approval, through the same activity path as a normal state change."""
    from plane.bgtasks.issue_activities_task import issue_activity
    from plane.workflows.services import apply_post_functions

    issue = Issue.objects.select_related("project").get(pk=request.issue_id)
    old_id = issue.state_id
    if old_id == request.to_state_id:
        return
    issue.state_id = request.to_state_id
    issue._workflow_transition = request.transition
    issue.save()
    # Post functions (assign to me, resolution) act for the person who asked for the move
    apply_post_functions(issue, old_id, request.to_state_id, request.requested_by or actor)
    issue_activity.delay(
        type="issue.activity.updated",
        requested_data=json.dumps({"state_id": str(request.to_state_id)}, cls=DjangoJSONEncoder),
        current_instance=json.dumps({"state_id": str(old_id) if old_id else None}),
        issue_id=str(issue.id),
        actor_id=str(actor.id),
        project_id=str(issue.project_id),
        epoch=int(timezone.now().timestamp()),
        notification=True,
    )


def decide(request, user, approve, reason=""):
    """Record one person's decision. Returns the updated request."""
    if request.status != ApprovalRequest.PENDING:
        raise ValidationError({"detail": "This request has already been decided."})
    if not can_decide(user, request):
        raise PermissionDenied("You are not one of the approvers for this move.")
    reason = str(reason or "").strip()[:1000]
    if not approve and not reason:
        raise ValidationError({"reason": "Say why you are rejecting it."})
    with transaction.atomic():
        request = ApprovalRequest.objects.select_for_update(of=("self",)).get(pk=request.pk)
        if request.status != ApprovalRequest.PENDING:
            raise ValidationError({"detail": "This request has already been decided."})
        if ApprovalDecision.objects.filter(request=request, user=user).exists():
            raise ValidationError({"detail": "You have already decided on this request."})
        ApprovalDecision.objects.create(
            request=request, user=user, approved=approve, reason=reason, project_id=request.project_id,
            workspace_id=request.workspace_id,
        )
        issue = request.issue
        to_name = request.to_state.name
        if not approve:
            request.status = ApprovalRequest.REJECTED
            request.reason = reason
            request.decided_at = timezone.now()
            request.save(update_fields=["status", "reason", "decided_at", "updated_at"])
            _record(issue, user, f"rejected moving this to {to_name}: {reason}", to_name)
            if request.requested_by_id and request.requested_by_id != user.id:
                _notify(request, [str(request.requested_by_id)], "approval", f"rejected moving this to {to_name}: {reason}", user)
            return request
        approved = ApprovalDecision.objects.filter(request=request, approved=True).count()
        if approved >= request.required_count:
            request.status = ApprovalRequest.APPROVED
            request.decided_at = timezone.now()
            request.save(update_fields=["status", "decided_at", "updated_at"])
            _record(issue, user, f"approved moving this to {to_name} ({approved} of {request.required_count})", to_name)
            _apply_move(request, user)
            if request.requested_by_id and request.requested_by_id != user.id:
                _notify(request, [str(request.requested_by_id)], "approval", f"approved moving this to {to_name}", user)
        else:
            _record(issue, user, f"approved moving this to {to_name} ({approved} of {request.required_count})", to_name)
    return request


def cancel_pending(issue, user):
    request = pending_for(issue.id)
    if request is None:
        raise NotFound("Nothing is waiting for approval.")
    if request.requested_by_id != user.id and not ProjectMember.objects.filter(
        project_id=issue.project_id, member=user, is_active=True, role=ADMIN
    ).exists():
        raise PermissionDenied("Only the person who asked, or a project admin, can cancel the request.")
    request.status = ApprovalRequest.CANCELLED
    request.decided_at = timezone.now()
    request.save(update_fields=["status", "decided_at", "updated_at"])
    _record(issue, user, f"cancelled the request to move this to {request.to_state.name}", request.to_state.name)
    return request


def supersede(request, user):
    """Another move was made directly: the open request no longer applies."""
    request.status = ApprovalRequest.CANCELLED
    request.decided_at = timezone.now()
    request.save(update_fields=["status", "decided_at", "updated_at"])
    _record(request.issue, user, f"cancelled the request to move this to {request.to_state.name}: the item was moved", request.to_state.name)
