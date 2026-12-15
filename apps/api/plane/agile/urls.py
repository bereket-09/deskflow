# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.agile import active_sprints, board, sections, views

P = "workspaces/<str:slug>/projects/<uuid:project_id>"

urlpatterns = [
    path("workspaces/<str:slug>/active-sprints/", active_sprints.ActiveSprintsView.as_view()),
    path(f"{P}/backlog/", views.BacklogView.as_view()),
    path(f"{P}/backlog/items/", views.BacklogItemsView.as_view()),
    path(f"{P}/backlog/move/", views.BacklogMoveView.as_view()),
    path(f"{P}/sections/", sections.SectionListView.as_view()),
    path(f"{P}/sections/move/", sections.SectionMoveView.as_view()),
    path(f"{P}/sections/<uuid:pk>/", sections.SectionDetailView.as_view()),
    path(f"{P}/board/", board.BoardView.as_view()),
    path(f"{P}/board/config/", board.BoardConfigView.as_view()),
    path(f"{P}/sprints/", views.SprintListView.as_view()),
    path(f"{P}/sprints/completed/", views.CompletedSprintsView.as_view()),
    path(f"{P}/sprints/<uuid:pk>/", views.SprintDetailView.as_view()),
    path(f"{P}/sprints/<uuid:pk>/start/", views.SprintStartView.as_view()),
    path(f"{P}/sprints/<uuid:pk>/complete/", views.SprintCompleteView.as_view()),
]
