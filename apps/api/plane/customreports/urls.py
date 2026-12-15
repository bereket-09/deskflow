# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.customreports import views

W = "workspaces/<str:slug>"

urlpatterns = [
    path(f"{W}/reports/", views.ReportListView.as_view()),
    path(f"{W}/reports/run/", views.ReportRunView.as_view()),
    path(f"{W}/reports/catalogue/", views.CatalogueView.as_view()),
    path(f"{W}/reports/check-formula/", views.FormulaCheckView.as_view()),
    path(f"{W}/reports/<uuid:pk>/", views.ReportDetailView.as_view()),
    path(f"{W}/reports/<uuid:pk>/run/", views.ReportRunSavedView.as_view()),
    path(f"{W}/reports/<uuid:pk>/schedules/", views.ReportScheduleListView.as_view()),
    path(f"{W}/report-schedules/<uuid:pk>/", views.ReportScheduleDetailView.as_view()),
    path(f"{W}/report-schedules/<uuid:pk>/send/", views.ReportScheduleSendNowView.as_view()),
]
