# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.workflows import views

P = "workspaces/<str:slug>/projects/<uuid:project_id>"

urlpatterns = [
    path(f"{P}/", views.ProjectWorkflowView.as_view()),
    path(f"{P}/transitions/", views.TransitionMapView.as_view()),
    path(f"{P}/generate-default/", views.GenerateDefaultView.as_view()),
    path(f"{P}/issues/<uuid:issue_id>/transitions/", views.IssueTransitionsView.as_view()),
    path(f"{P}/issues/<uuid:issue_id>/approval/", views.IssueApprovalView.as_view()),
    path(f"{P}/issues/<uuid:issue_id>/approval/decide/", views.ApprovalDecisionView.as_view()),
    path(f"{P}/approvals/", views.MyApprovalsView.as_view()),
]
