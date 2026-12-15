# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.branding import views

urlpatterns = [
    path("workspaces/<str:slug>/", views.WorkspaceBrandingView.as_view()),
    path("workspaces/<str:slug>/looks/", views.LookListView.as_view()),
    path("workspaces/<str:slug>/looks/<uuid:pk>/", views.LookDetailView.as_view()),
    path("workspaces/<str:slug>/looks/<uuid:pk>/activate/", views.LookActivateView.as_view()),
    path("workspaces/<str:slug>/sign-in/", views.SignInLookChoiceView.as_view()),
    path("public/sign-in/", views.PublicSignInLookView.as_view()),
    path("public/<str:slug>/", views.PublicBrandingView.as_view()),
]
