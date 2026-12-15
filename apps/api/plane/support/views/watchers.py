# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Watchers of a work item: people who get its notifications without being assignee. Stored as Plane subscribers."""

from rest_framework import status
from rest_framework.response import Response

from plane.db.models import Issue, IssueSubscriber, ProjectMember
from plane.support.views.base import SupportTeamView


def _issue(view, issue_id):
    """The issue, only when the caller is an active member of its project."""
    issue = Issue.issue_objects.filter(pk=issue_id, workspace=view.workspace).select_related("project").first()
    if issue is None or not ProjectMember.objects.filter(
        project_id=issue.project_id, member=view.request.user, is_active=True, role__gte=15
    ).exists():
        return None
    return issue


def watchers_payload(issue):
    rows = IssueSubscriber.objects.filter(issue=issue, subscriber__is_active=True).select_related("subscriber")
    return [
        {
            "user": str(r.subscriber_id),
            "name": r.subscriber.display_name or r.subscriber.email,
            "avatar": r.subscriber.avatar_url,
        }
        for r in rows
    ]


class IssueWatchersView(SupportTeamView):
    """GET lists watchers; POST {user} adds one (default: yourself); DELETE ?user= removes one (default: yourself)."""

    def get(self, request, slug, issue_id):
        issue = _issue(self, issue_id)
        if issue is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        return Response(watchers_payload(issue))

    def post(self, request, slug, issue_id):
        issue = _issue(self, issue_id)
        if issue is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        target = request.data.get("user") or str(request.user.id)
        if not ProjectMember.objects.filter(project_id=issue.project_id, member_id=target, is_active=True).exists():
            return Response({"user": ["Only members of the project can watch"]}, status=status.HTTP_400_BAD_REQUEST)
        IssueSubscriber.objects.get_or_create(
            issue=issue, subscriber_id=target, defaults={"project_id": issue.project_id, "workspace_id": issue.workspace_id}
        )
        return Response(watchers_payload(issue), status=status.HTTP_201_CREATED)

    def delete(self, request, slug, issue_id):
        issue = _issue(self, issue_id)
        if issue is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        target = request.query_params.get("user") or str(request.user.id)
        for row in IssueSubscriber.objects.filter(issue=issue, subscriber_id=target):
            row.delete()
        return Response(watchers_payload(issue))
