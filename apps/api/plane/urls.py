# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""plane URL Configuration"""

from django.apps import apps
from django.conf import settings
from django.urls import include, path, re_path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)

handler404 = "plane.app.views.error_404.custom_404_view"

urlpatterns = [
    path("api/", include("plane.app.urls")),
    path("api/public/", include("plane.space.urls")),
    path("api/support/", include("plane.support.urls")),
    path("api/status-page/", include("plane.statuspage.urls")),
    path("api/time/", include("plane.timetracking.urls")),
    path("api/workitems/", include("plane.workitems.urls")),
    path("api/agile/", include("plane.agile.urls")),
    path("api/branding/", include("plane.branding.urls")),
    path("api/slack/", include("plane.slackbridge.urls")),
    path("api/reports/", include("plane.reports.urls")),
    path("api/workflows/", include("plane.workflows.urls")),
    path("api/jql/", include("plane.jql.urls")),
    path("api/checklists/", include("plane.checklists.urls")),
    path("api/teams/", include("plane.teams.urls")),
    path("api/access/", include("plane.access.urls")),
    path("api/roles/", include("plane.roles.urls")),
    path("api/planning/", include("plane.planning.urls")),
    path("api/initiatives/", include("plane.initiatives.urls")),
    path("api/realtime/", include("plane.realtime.urls")),
    path("api/audit/", include("plane.audit.urls")),
    path("api/templates/", include("plane.templates.urls")),
    path("api/automation/", include("plane.automation.urls")),
    path("api/recurring/", include("plane.recurring.urls")),
    path("api/vcs/", include("plane.vcs.urls")),
    path("api/custom-reports/", include("plane.customreports.urls")),
    path("api/instances/", include("plane.license.urls")),
    path("api/v1/", include("plane.api.urls")),
    path("auth/", include("plane.authentication.urls")),
    path("", include("plane.web.urls")),
]

if settings.ENABLE_DRF_SPECTACULAR:
    urlpatterns += [
        path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
        path(
            "api/schema/swagger-ui/",
            SpectacularSwaggerView.as_view(url_name="schema"),
            name="swagger-ui",
        ),
        path(
            "api/schema/redoc/",
            SpectacularRedocView.as_view(url_name="schema"),
            name="redoc",
        ),
    ]

if settings.DEBUG and apps.is_installed("debug_toolbar"):
    try:
        import debug_toolbar

        urlpatterns = [re_path(r"^__debug__/", include(debug_toolbar.urls))] + urlpatterns
    except ImportError:
        pass
