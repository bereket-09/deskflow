# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.timetracking import views

I = "workspaces/<str:slug>/projects/<uuid:project_id>/issues/<uuid:issue_id>"

urlpatterns = [
    path(f"{I}/time/", views.IssueTimeView.as_view()),
    path(f"{I}/worklogs/", views.IssueWorkLogListView.as_view()),
    path(f"{I}/worklogs/<uuid:pk>/", views.IssueWorkLogDetailView.as_view()),
    path("workspaces/<str:slug>/timesheet/", views.TimesheetView.as_view()),
    # fork: approvals
    path("workspaces/<str:slug>/timesheet/review/", views.WorkLogReviewView.as_view()),
]
