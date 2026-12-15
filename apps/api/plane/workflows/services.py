# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Workflow engine: which state moves are allowed, validators, and post functions."""

# Python imports
import uuid

# Django imports
from django.utils import timezone

# Third party imports
from rest_framework.exceptions import ValidationError

# Module imports
from plane.db.models import Issue, IssueAssignee, IssueComment, ProjectMember, State
from plane.roles import services as custom_roles
from plane.workflows import approvals
from plane.workflows.models import Workflow

NO_TRANSITION_REASON = "Your role does not allow changing the status."

FIELDS = ("assignee", "estimate", "resolution", "comment")
ROLE_NAMES = {20: "project admins", 15: "members", 5: "guests"}
COMPLETED, CANCELLED = "completed", "cancelled"


# ----------------------------------------------------------------------------- helpers
def get_enabled_workflow(project_id):
    return Workflow.objects.filter(project_id=project_id, is_enabled=True).first()


def _as_id(value):
    """Accept a State, a UUID or a string; return the string id (or None)."""
    if value is None or value == "":
        return None
    if isinstance(value, State):
        return str(value.id)
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError):
        return None


def _role(user, project_id):
    return (
        ProjectMember.objects.filter(project_id=project_id, member=user, is_active=True)
        .values_list("role", flat=True)
        .first()
    )


def _assignee_ids(issue):
    return {str(i) for i in IssueAssignee.objects.filter(issue_id=issue.id).values_list("assignee_id", flat=True)}


def _has_estimate(issue):
    if issue.estimate_point_id or issue.point is not None:
        return True
    try:
        from plane.timetracking.models import IssueEstimate

        return IssueEstimate.objects.filter(issue_id=issue.id, original_minutes__isnull=False).exists()
    except Exception:  # time tracking app not installed
        return False


def _resolution(issue):
    from plane.workitems.models import IssueExtra

    return IssueExtra.objects.filter(issue_id=issue.id).values_list("resolution", flat=True).first() or ""


def _incomplete_checklist(issue):
    try:
        from plane.checklists.services import incomplete_mandatory
    except ImportError:
        return 0
    return incomplete_mandatory(issue) or 0


def _conditions_reason(conditions, role, assignees, user, from_name, to_name):
    """Return None when the conditions pass, else a message."""
    conditions = conditions or {}
    roles = conditions.get("roles") or []
    if roles and role not in roles:
        who = " or ".join(ROLE_NAMES.get(r, str(r)) for r in sorted(roles, reverse=True))
        return f"Only {who} can move an item from {from_name} to {to_name}."
    if conditions.get("only_assignee") and str(user.id) not in assignees:
        return f"Only an assignee can move this item to {to_name}."
    return None


def _validators_reason(issue, validators, post, to_state, workflow):
    """Return None when the validators pass, else a message."""
    validators = validators or {}
    post = post or {}
    name = to_state.name
    required = validators.get("require_fields") or []
    if "assignee" in required and not post.get("assign_to_me") and not _assignee_ids(issue):
        return f"Assign the item before moving it to {name}"
    if "estimate" in required and not _has_estimate(issue):
        return f"Add an estimate before moving it to {name}"
    if "resolution" in required:
        auto = post.get("set_resolution") or (
            workflow.set_resolution_on_done and to_state.group == COMPLETED
        )
        if not auto and not _resolution(issue):
            return f"Set a resolution before moving it to {name}"
    if "comment" in required and not IssueComment.objects.filter(issue_id=issue.id).exists():
        return f"Add a comment before moving it to {name}"
    if validators.get("require_checklist_complete") and _incomplete_checklist(issue):
        return f"Complete the mandatory checklist items before moving it to {name}"
    return None


def evaluate(issue, to_state, user, workflow, transitions, states_by_id, role=None, assignees=None):
    """Return (allowed, reason, transition, name) for moving ``issue`` to ``to_state``."""
    from_id = str(issue.state_id) if issue.state_id else None
    from_state = states_by_id.get(from_id)
    from_name = from_state.name if from_state else "its current state"
    to_id = str(to_state.id)
    candidates = [t for t in transitions if str(t.to_state_id) == to_id and (t.from_state_id is None or str(t.from_state_id) == from_id)]
    # A transition tied to the exact from-state wins over an "any state" one
    candidates.sort(key=lambda t: t.from_state_id is None)
    if not candidates:
        if workflow.allow_any_to_done and to_state.group == COMPLETED:
            return True, "", None, to_state.name
        if workflow.allow_from_any_to_cancelled and to_state.group == CANCELLED:
            return True, "", None, to_state.name
        return False, f"Moving from {from_name} to {to_state.name} is not allowed by this project's workflow.", None, to_state.name

    role = role if role is not None else _role(user, issue.project_id)
    assignees = assignees if assignees is not None else _assignee_ids(issue)
    first_reason = None
    for t in candidates:
        reason = _conditions_reason(t.conditions, role, assignees, user, from_name, to_state.name)
        if reason is None:
            reason = _validators_reason(issue, t.validators, t.post_functions, to_state, workflow)
        if reason is None:
            return True, "", t, t.name or to_state.name
        first_reason = first_reason or reason
    return False, first_reason, None, candidates[0].name or to_state.name


def _project_states(project_id):
    return {str(s.id): s for s in State.objects.filter(project_id=project_id)}


# ----------------------------------------------------------------------------- public engine
def allowed_targets(issue, user):
    """Every other state of the project as {to_state_id, name, allowed, reason}."""
    states = _project_states(issue.project_id)
    workflow = get_enabled_workflow(issue.project_id)
    result = []
    current = str(issue.state_id) if issue.state_id else None
    transitions = list(workflow.transitions.all()) if workflow else []
    role = _role(user, issue.project_id)
    assignees = _assignee_ids(issue)
    no_transition = custom_roles.lacks_custom(user, issue.project_id, "transition_items")
    for sid, state in sorted(states.items(), key=lambda kv: (kv[1].sequence, kv[1].name)):
        if sid == current:
            continue
        if no_transition:
            result.append({"to_state_id": sid, "name": state.name, "allowed": False, "reason": NO_TRANSITION_REASON, "needs_approval": False})
            continue
        if workflow is None:
            result.append({"to_state_id": sid, "name": state.name, "allowed": True, "reason": "", "needs_approval": False})
            continue
        allowed, reason, used, name = evaluate(issue, state, user, workflow, transitions, states, role, assignees)
        result.append(
            {
                "to_state_id": sid, "name": name, "allowed": allowed, "reason": reason or "",
                "needs_approval": bool(allowed and approvals.config_of(used)),
            }
        )
    return result


def check_transition(issue, to_state_id, user, payload=None):
    """Raise ValidationError({"state_id": message}) unless the move is allowed. Returns the transition used."""
    to_id = _as_id(to_state_id)
    if to_id is None or to_id == (str(issue.state_id) if issue.state_id else None):
        return None
    workflow = get_enabled_workflow(issue.project_id)
    if workflow is None:
        return None
    states = _project_states(issue.project_id)
    to_state = states.get(to_id)
    if to_state is None:  # let Plane's own serializer report invalid states
        return None
    transitions = list(workflow.transitions.all())
    allowed, reason, transition, _ = evaluate(issue, to_state, user, workflow, transitions, states)
    if not allowed:
        raise ValidationError({"state_id": reason})
    return transition


def enforce_transition(issue, new_state_id, user, payload=None):
    """Called by the core issue update before saving. Remembers the transition for apply_post_functions.

    Returns the pending ApprovalRequest when the transition needs approval: the caller must then leave the state
    alone. Returns None when the move can go ahead."""
    transition = check_transition(issue, new_state_id, user, payload)
    issue._workflow_transition = transition
    to_id = _as_id(new_state_id)
    if to_id is None or to_id == (str(issue.state_id) if issue.state_id else None):
        return None
    if approvals.config_of(transition):
        to_state = State.objects.filter(pk=to_id, project_id=issue.project_id).first()
        return approvals.request_approval(issue, transition, to_state, user)
    # A direct move elsewhere makes an open approval request pointless
    pending = approvals.pending_for(issue.id)
    if pending is not None:
        approvals.supersede(pending, user)
    return None


def apply_post_functions(issue, from_state, to_state, user):
    """Run the transition's post functions and the on-enter-done rule after the state changed."""
    from_id, to_id = _as_id(from_state), _as_id(to_state)
    if to_id is None or from_id == to_id:
        return
    workflow = get_enabled_workflow(issue.project_id)
    if workflow is None:
        return
    to = State.objects.filter(pk=to_id, project_id=issue.project_id).first()
    if to is None:
        return
    transition = getattr(issue, "_workflow_transition", None)
    if transition is None:
        # Conditions only: validators already ran before the save
        for t in workflow.transitions.all():
            if str(t.to_state_id) == to_id and (t.from_state_id is None or str(t.from_state_id) == from_id):
                if _conditions_reason(t.conditions, _role(user, issue.project_id), _assignee_ids(issue), user, "", "") is None:
                    transition = t
                    break
    post = (transition.post_functions if transition else None) or {}

    if post.get("clear_assignee"):
        IssueAssignee.objects.filter(issue_id=issue.id).delete()
    if post.get("assign_to_me") and str(user.id) not in _assignee_ids(issue):
        IssueAssignee.objects.create(
            issue_id=issue.id, assignee=user, project_id=issue.project_id, workspace_id=issue.workspace_id
        )

    resolution = post.get("set_resolution")
    if not resolution and workflow.set_resolution_on_done and to.group == COMPLETED:
        resolution = "Done"
    if resolution:
        from plane.workitems.models import IssueExtra

        extra = IssueExtra.objects.filter(issue_id=issue.id).first()
        if extra is None:
            IssueExtra.objects.create(
                issue_id=issue.id,
                project_id=issue.project_id,
                workspace_id=issue.workspace_id,
                resolution=str(resolution)[:64],
                resolved_at=timezone.now() if to.group == COMPLETED else None,
            )
        elif not extra.resolution or post.get("set_resolution"):
            extra.resolution = str(resolution)[:64]
            if to.group == COMPLETED and not extra.resolved_at:
                extra.resolved_at = timezone.now()
            extra.save(update_fields=["resolution", "resolved_at", "updated_at"])


def transition_map(project_id, user):
    """{"enabled": bool, "transitions": {from_state_id: [to_state_id, ...]}} for the requesting user.

    Only the static rules are evaluated (shortcuts, roles). Item-level rules (assignee, validators) are
    checked when the move is actually made.
    """
    if custom_roles.lacks_custom(user, project_id, "transition_items"):
        return {"enabled": True, "transitions": {}, "can_transition": False}
    workflow = get_enabled_workflow(project_id)
    if workflow is None:
        return {"enabled": False, "transitions": {}}
    states = _project_states(project_id)
    role = _role(user, project_id)
    transitions = list(workflow.transitions.all())
    result = {}
    needs = {}
    for from_id, from_state in states.items():
        targets = []
        approval_targets = []
        for to_id, to_state in states.items():
            if to_id == from_id:
                continue
            ok = False
            candidates = [
                t for t in transitions if str(t.to_state_id) == to_id and (t.from_state_id is None or str(t.from_state_id) == from_id)
            ]
            for t in candidates:
                roles = (t.conditions or {}).get("roles") or []
                if not roles or role in roles:  # only_assignee depends on the item, so it is left to the item check
                    ok = True
                    if approvals.config_of(t):
                        approval_targets.append(to_id)
                    break
            if not candidates:
                ok = (workflow.allow_any_to_done and to_state.group == COMPLETED) or (
                    workflow.allow_from_any_to_cancelled and to_state.group == CANCELLED
                )
            if ok:
                targets.append(to_id)
        result[from_id] = targets
        if approval_targets:
            needs[from_id] = approval_targets
    return {"enabled": True, "transitions": result, "needs_approval": needs}
