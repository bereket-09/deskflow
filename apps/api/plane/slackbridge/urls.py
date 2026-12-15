# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.slackbridge import views

P = "workspaces/<str:slug>/projects/<uuid:project_id>"

urlpatterns = [
    path(f"{P}/hooks/", views.HookListView.as_view()),
    path(f"{P}/hooks/<uuid:pk>/", views.HookDetailView.as_view()),
    path(f"{P}/hooks/<uuid:pk>/test/", views.HookTestView.as_view()),
    path("workspaces/<str:slug>/reminder-settings/", views.ReminderSettingsView.as_view()),
]
