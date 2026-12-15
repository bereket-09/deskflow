# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.planning import views

P = "workspaces/<str:slug>/projects/<uuid:project_id>"

urlpatterns = [
    path(f"{P}/overlay/", views.OverlayView.as_view()),
    path(f"{P}/cascade/", views.CascadeView.as_view()),
    path(f"{P}/dependencies/", views.DependencyListView.as_view()),
    path(f"{P}/dependencies/<uuid:relation_id>/", views.DependencyDetailView.as_view()),
    path(f"{P}/issues/<uuid:issue_id>/milestone/", views.MilestoneView.as_view()),
    path(f"{P}/baselines/", views.BaselineListView.as_view()),
    path(f"{P}/baselines/<uuid:baseline_id>/", views.BaselineDetailView.as_view()),
    path("workspaces/<str:slug>/workload/", views.WorkloadView.as_view()),
    path("workspaces/<str:slug>/timeline/", views.WorkspaceTimelineView.as_view()),
]
