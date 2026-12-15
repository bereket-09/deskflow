# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from . import views

P = "workspaces/<str:slug>"

urlpatterns = [
    path(f"{P}/logs/", views.AuditLogListView.as_view()),
    path(f"{P}/logs/export/", views.AuditLogExportView.as_view()),
    path(f"{P}/settings/", views.AuditSettingsView.as_view()),
    path(f"{P}/gdpr/<uuid:user_id>/export/", views.GdprExportView.as_view()),
    path(f"{P}/gdpr/<uuid:user_id>/anonymise/", views.GdprAnonymiseView.as_view()),
]
