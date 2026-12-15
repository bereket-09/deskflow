# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.workitems import views

P = "workspaces/<str:slug>/projects/<uuid:project_id>"

urlpatterns = [
    path("workspaces/<str:slug>/types/", views.WorkspaceTypesView.as_view()),
    path("workspaces/<str:slug>/smart-links/", views.SmartLinksView.as_view()),
    path("workspaces/<str:slug>/users/<uuid:user_id>/recent-work/", views.UserRecentWorkView.as_view()),
    path(f"{P}/config/", views.ProjectConfigView.as_view()),
    path(f"{P}/types/", views.ProjectTypesView.as_view()),
    path(f"{P}/versions/", views.VersionListView.as_view()),
    path(f"{P}/versions/<uuid:pk>/", views.VersionDetailView.as_view()),
    path(f"{P}/versions/<uuid:pk>/notes/", views.VersionNotesView.as_view()),
    path(f"{P}/components/", views.ComponentListView.as_view()),
    path(f"{P}/components/<uuid:pk>/", views.ComponentDetailView.as_view()),
    path(f"{P}/fields/", views.CustomFieldListView.as_view()),
    path(f"{P}/fields/<uuid:pk>/", views.CustomFieldDetailView.as_view()),
    path(f"{P}/issue-fields/", views.IssueFieldsBulkView.as_view()),
    path(f"{P}/issues/<uuid:issue_id>/fields/", views.IssueFieldsView.as_view()),
    path(f"{P}/issues/<uuid:issue_id>/rollup/", views.IssueRollupView.as_view()),
    path(f"{P}/epics/", views.EpicListView.as_view()),
    path(f"{P}/epic-links/", views.EpicLinksView.as_view()),
    path(f"{P}/epics/<uuid:issue_id>/children/", views.EpicChildrenView.as_view()),
]
