# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.checklists import views

P = "workspaces/<str:slug>/projects/<uuid:project_id>"

urlpatterns = [
    path(f"{P}/issues/<uuid:issue_id>/checklists/", views.IssueChecklistListView.as_view()),
    path(f"{P}/checklists/<uuid:pk>/", views.ChecklistDetailView.as_view()),
    path(f"{P}/checklists/<uuid:checklist_id>/items/", views.ChecklistItemCreateView.as_view()),
    path(f"{P}/items/reorder/", views.ChecklistItemReorderView.as_view()),
    path(f"{P}/items/<uuid:pk>/", views.ChecklistItemDetailView.as_view()),
    path(f"{P}/progress/", views.ChecklistProgressView.as_view()),
    path(f"{P}/templates/", views.ChecklistTemplateListView.as_view()),
    path(f"{P}/templates/<uuid:pk>/", views.ChecklistTemplateDetailView.as_view()),
    path(f"{P}/issues/<uuid:issue_id>/apply-template/", views.ApplyChecklistTemplateView.as_view()),
]
