# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.vcs import views

urlpatterns = [
    path("hooks/<uuid:connection_id>/", views.WebhookView.as_view()),
    path("workspaces/<str:slug>/connections/", views.ConnectionListView.as_view()),
    path("workspaces/<str:slug>/connections/<uuid:pk>/", views.ConnectionDetailView.as_view()),
    path("workspaces/<str:slug>/connections/<uuid:pk>/rotate-secret/", views.ConnectionRotateView.as_view()),
    path("workspaces/<str:slug>/issues/<uuid:issue_id>/links/", views.IssueLinksView.as_view()),
]
