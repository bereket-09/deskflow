# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.reports import views

P = "workspaces/<str:slug>/projects/<uuid:project_id>"

urlpatterns = [
    path(f"{P}/sprints/", views.SprintOptionsView.as_view()),
    path(f"{P}/burndown/", views.BurndownReportView.as_view()),
    path(f"{P}/velocity/", views.VelocityReportView.as_view()),
    path(f"{P}/sprint-report/", views.SprintReportView.as_view()),
    path(f"{P}/created-vs-resolved/", views.CreatedVsResolvedView.as_view()),
    path(f"{P}/cumulative-flow/", views.CumulativeFlowView.as_view()),
    path(f"{P}/control-chart/", views.ControlChartView.as_view()),
    path(f"{P}/time-in-status/", views.TimeInStatusView.as_view()),
]
