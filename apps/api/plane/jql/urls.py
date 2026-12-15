# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.jql import views

W = "workspaces/<str:slug>"

urlpatterns = [
    path(f"{W}/search/", views.JqlSearchView.as_view()),
    path(f"{W}/search/export/", views.JqlExportCsvView.as_view()),
    path(f"{W}/autocomplete/", views.JqlAutocompleteView.as_view()),
    path(f"{W}/fields/", views.JqlFieldsView.as_view()),
    path(f"{W}/filters/", views.SavedFilterListCreateView.as_view()),
    path(f"{W}/filters/<uuid:pk>/", views.SavedFilterDetailView.as_view()),
    path(f"{W}/filters/<uuid:pk>/favourite/", views.SavedFilterFavouriteView.as_view()),
]
