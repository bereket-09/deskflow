# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.templates import views

W = "workspaces/<str:slug>"
P = f"{W}/projects/<uuid:project_id>"

urlpatterns = [
    path(f"{P}/work-item-templates/", views.WorkItemTemplateListView.as_view()),
    path(f"{P}/work-item-templates/<uuid:pk>/", views.WorkItemTemplateDetailView.as_view()),
    path(f"{P}/work-item-templates/<uuid:pk>/create/", views.WorkItemTemplateCreateView.as_view()),
    path(f"{P}/issues/<uuid:issue_id>/apply-template/", views.ApplyWorkItemTemplateView.as_view()),
    path(f"{P}/save-as-template/", views.SaveProjectAsTemplateView.as_view()),
    path(f"{W}/project-templates/", views.ProjectTemplateListView.as_view()),
    path(f"{W}/project-templates/<uuid:pk>/", views.ProjectTemplateDetailView.as_view()),
    path(f"{W}/project-templates/<uuid:pk>/create-project/", views.CreateProjectFromTemplateView.as_view()),
]
