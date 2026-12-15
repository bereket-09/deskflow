# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.roles import views

urlpatterns = [
    path("workspaces/<str:slug>/", views.RolesView.as_view()),
    path("workspaces/<str:slug>/builtin-field-rules/", views.BuiltinFieldRulesView.as_view()),
    path("workspaces/<str:slug>/<uuid:pk>/", views.RoleDetailView.as_view()),
    path("workspaces/<str:slug>/projects/<uuid:project_id>/assignments/", views.ProjectAssignmentsView.as_view()),
    path("workspaces/<str:slug>/projects/<uuid:project_id>/my-permissions/", views.MyPermissionsView.as_view()),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/issues/<uuid:issue_id>/restriction/",
        views.ItemRestrictionView.as_view(),
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/members/<uuid:user_id>/",
        views.ProjectMemberRoleView.as_view(),
    ),
]
