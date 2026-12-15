# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.teams import views

W = "workspaces/<str:slug>/teams"

urlpatterns = [
    path(f"{W}/", views.TeamListView.as_view()),
    path(f"{W}/<uuid:pk>/", views.TeamDetailView.as_view()),
]
