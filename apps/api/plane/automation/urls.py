# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.automation import views

P = "workspaces/<str:slug>/projects/<uuid:project_id>"

urlpatterns = [
    path(f"{P}/rules/", views.RuleListView.as_view()),
    path(f"{P}/rules/<uuid:pk>/", views.RuleDetailView.as_view()),
    path(f"{P}/rules/<uuid:pk>/run/", views.RuleRunView.as_view()),
    path(f"{P}/runs/", views.RunListView.as_view()),
]
