# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.statuspage import views

urlpatterns = [
    path("public/<str:slug>/", views.StatusPageFeedView.as_view()),
    path("public/<str:slug>/subscribe/", views.SubscribeView.as_view()),
    path("public/<str:slug>/confirm/<str:token>/", views.ConfirmSubscriptionView.as_view()),
    path("public/<str:slug>/unsubscribe/<str:token>/", views.UnsubscribeView.as_view()),
    path("public/<str:slug>/preferences/<str:token>/", views.SubscriberPreferencesView.as_view()),
    path("workspaces/<str:slug>/components/", views.StatusComponentsView.as_view()),
    path("workspaces/<str:slug>/components/<uuid:pk>/", views.StatusComponentsView.as_view()),
    path("workspaces/<str:slug>/settings/", views.StatusPageSettingsView.as_view()),
    path("workspaces/<str:slug>/subscribers/", views.StatusSubscribersView.as_view()),
    path("workspaces/<str:slug>/subscribers/<uuid:pk>/", views.StatusSubscribersView.as_view()),
    path("workspaces/<str:slug>/incidents/", views.StatusPageIncidentsView.as_view()),
    path("workspaces/<str:slug>/incidents/<uuid:pk>/", views.StatusPageIncidentsView.as_view()),
]
