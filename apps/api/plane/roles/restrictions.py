# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Restricted work items: who may see an item that has an ItemRestriction.

`hide_restricted(queryset)` is called by the Issue managers (plane/db/models/issue.py), so every normal read of
issues - lists, detail, search, JQL, boards, reports - drops the restricted items the current person may not see.

Who is "the current person": the signed-in user of the request being served (django-crum), or whoever a background
job explicitly acts for with `acting_as(user)` (exports). Code with neither (migrations, system jobs) is not
filtered. A request with no signed-in user (public boards) sees no restricted items.

Visible to: people in the allow-list, holders of an allow-listed custom role in the project, project admins, workspace
admins and - while the restriction's "assignees and reporter can see" option is on (the default) - the item's
assignees and creator (the reporter).
"""

import contextlib
from contextvars import ContextVar

from crum import get_current_request
from django.db.models import BooleanField, Exists, F, Func, OuterRef

_NOT_SET = object()
_acting = ContextVar("restriction_acting_user", default=_NOT_SET)

ADMIN = 20


@contextlib.contextmanager
def acting_as(user):
    """Run a block (e.g. an export job) with restricted items filtered as `user` would see them."""
    token = _acting.set(user)
    try:
        yield
    finally:
        _acting.reset(token)


def _viewer():
    """(filtering_active, user_or_None, cache_holder)."""
    acting = _acting.get()
    if acting is not _NOT_SET:
        return True, acting, None
    request = get_current_request()
    if request is None:
        return False, None, None
    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        return True, None, request
    return True, user, request


def _role_in_allowed(outer_field):
    """SQL: role_id = ANY(<restriction>.allowed_roles)"""
    return Func(
        F("role_id"),
        OuterRef(outer_field),
        template="%(expressions)s)",
        arg_joiner=" = ANY(",
        output_field=BooleanField(),
    )


def hidden_issues(user, holder=None, ref="pk"):
    """ItemRestriction rows (as a subquery filtered on issue) that `user` is NOT allowed through.

    Everything is decided inside the one SQL statement (no extra queries per request): the allow-list,
    the issue's creator, project admins, workspace admins and holders of an allow-listed custom role."""
    from plane.db.models import IssueAssignee, ProjectMember, WorkspaceMember
    from plane.roles.models import ItemRestriction, RoleAssignment

    rows = ItemRestriction.objects.filter(issue_id=OuterRef(ref))
    if user is None:
        return rows
    return (
        rows.exclude(allowed_users__contains=[user.id])
        .annotate(
            _gac_involved=Exists(
                IssueAssignee.objects.filter(issue_id=OuterRef("issue_id"), assignee=user)
            ),
        )
        .exclude(allow_involved=True, issue__created_by_id=user.id)
        .exclude(allow_involved=True, _gac_involved=True)
        .annotate(
            _gac_project_admin=Exists(
                ProjectMember.objects.filter(
                    project_id=OuterRef("project_id"), member=user, role=ADMIN, is_active=True
                )
            ),
            _gac_ws_admin=Exists(
                WorkspaceMember.objects.filter(
                    workspace_id=OuterRef("workspace_id"), member=user, role=ADMIN, is_active=True
                )
            ),
            _gac_role=Exists(
                RoleAssignment.objects.filter(
                    project_id=OuterRef("project_id"),
                    member=user,
                )
                .filter(_role_in_allowed("allowed_roles"))
            ),
        )
        .filter(_gac_project_admin=False, _gac_ws_admin=False, _gac_role=False)
    )


def _any_restrictions(holder):
    """Whether any item is restricted at all. Usually none are, and then the filter is skipped: building it costs
    ~10 ms of Python per Issue queryset and big list queries make a dozen of them. Asked once per request."""
    from plane.roles.models import ItemRestriction

    cached = getattr(holder, "_gac_any_restrictions", None) if holder is not None else None
    if cached is not None:
        return cached
    found = ItemRestriction.objects.exists()
    if holder is not None and not found:
        # forget_no_restrictions() clears this when a restriction is saved during the same request
        holder._gac_any_restrictions = False
    return found


def forget_no_restrictions(**kwargs):
    """post_save on ItemRestriction: the request that made it must start filtering at once."""
    request = get_current_request()
    if request is not None and hasattr(request, "_gac_any_restrictions"):
        del request._gac_any_restrictions


def hide_restricted(queryset, ref="pk"):
    """Drop the restricted issues the current person may not see (no-op outside a request / acting_as block).

    `ref` is the queryset's column that holds the issue id ("pk" for issues, "issue_id" for rows that belong to one)."""
    active, user, holder = _viewer()
    if not active or not _any_restrictions(holder):
        return queryset
    return queryset.exclude(Exists(hidden_issues(user, holder, ref=ref)))


def visible_issue_q(ref):
    """A condition for aggregate filters over a join (Count(..., filter=visible_issue_q("issue_cycle__issue_id")))."""
    from django.db.models import Q

    active, user, holder = _viewer()
    if not active or not _any_restrictions(holder):
        return Q()
    return ~Q(Exists(hidden_issues(user, holder, ref=ref)))


def restricted_issue_ids(issue_ids):
    """The ids among `issue_ids` that carry a restriction at all, whoever asks (for system jobs that post to a
    shared place such as a Slack channel, where nothing can be filtered per reader)."""
    from plane.roles.models import ItemRestriction

    ids = list(issue_ids)
    if not ids:
        return set()
    return {str(i) for i in ItemRestriction.objects.filter(issue_id__in=ids).values_list("issue_id", flat=True)}


def is_restricted(issue_id):
    return bool(restricted_issue_ids([issue_id]))


def can_see(user, issue_id):
    """True when `user` may see the item (not restricted, or on its allow-list). Ignores request context."""
    from plane.db.models import Issue

    with acting_as(user):
        return Issue.objects.filter(pk=issue_id).exists()


def hidden_issue_ids(user, issue_ids):
    """The subset of `issue_ids` (restricted items) that `user` may not see. For notifications and exports."""
    from plane.db.models import Issue

    ids = list(issue_ids)
    if not ids:
        return set()
    with acting_as(user):
        visible = {str(pk) for pk in Issue.objects.filter(pk__in=ids).values_list("pk", flat=True)}
    return {i for i in ids if str(i) not in visible}


def allowed_audience(issue, user_ids):
    """Of `user_ids`, who may be told about / see `issue` (all of them when it is not restricted).

    Used by the notification task, which runs without a request."""
    from plane.db.models import ProjectMember, WorkspaceMember
    from plane.roles.models import ItemRestriction, RoleAssignment

    if issue is None:
        return set(user_ids)
    row = ItemRestriction.objects.filter(issue_id=issue.pk).first()
    if row is None:
        return set(user_ids)
    from plane.db.models import IssueAssignee

    allowed = {str(u) for u in row.allowed_users}
    if row.allow_involved:
        if issue.created_by_id:
            allowed.add(str(issue.created_by_id))
        allowed.update(str(a) for a in IssueAssignee.objects.filter(issue_id=issue.pk).values_list("assignee_id", flat=True))
    allowed.update(
        str(m)
        for m in ProjectMember.objects.filter(project_id=issue.project_id, role=ADMIN, is_active=True).values_list(
            "member_id", flat=True
        )
    )
    allowed.update(
        str(m)
        for m in WorkspaceMember.objects.filter(workspace_id=issue.workspace_id, role=ADMIN, is_active=True).values_list(
            "member_id", flat=True
        )
    )
    if row.allowed_roles:
        allowed.update(
            str(m)
            for m in RoleAssignment.objects.filter(project_id=issue.project_id, role_id__in=row.allowed_roles).values_list(
                "member_id", flat=True
            )
        )
    return {u for u in user_ids if str(u) in allowed}
