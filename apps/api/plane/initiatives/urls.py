# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.initiatives import views

W = "workspaces/<str:slug>"

urlpatterns = [
    path(f"{W}/", views.InitiativeListView.as_view()),
    path(f"{W}/epic-options/", views.EpicOptionsView.as_view()),
    path(f"{W}/project-health/", views.ProjectHealthView.as_view()),
    path(f"{W}/<uuid:initiative_id>/", views.InitiativeDetailView.as_view()),
    path(f"{W}/<uuid:initiative_id>/epics/", views.InitiativeEpicView.as_view()),
    path(f"{W}/<uuid:initiative_id>/epics/<uuid:issue_id>/", views.InitiativeEpicView.as_view()),
    path(f"{W}/<uuid:initiative_id>/projects/", views.InitiativeProjectView.as_view()),
    path(f"{W}/<uuid:initiative_id>/projects/<uuid:project_id>/", views.InitiativeProjectView.as_view()),
    path(f"{W}/projects/<uuid:project_id>/updates/", views.ProjectUpdateListView.as_view()),
    path(f"{W}/projects/<uuid:project_id>/updates/<uuid:update_id>/", views.ProjectUpdateDetailView.as_view()),
]
