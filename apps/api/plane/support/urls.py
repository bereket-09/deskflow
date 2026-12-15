# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.urls import path

from plane.support.views import board, boards, impact, inbound, knowledge, merge, ops, portal, regions, reports, sla, team, watchers

W = "workspaces/<str:slug>"

urlpatterns = [
    # ---- team
    path(f"{W}/projects/<uuid:project_id>/assignee-counts/", board.AssigneeCountsView.as_view()),
    path(f"{W}/customers/", team.CustomerListView.as_view()),
    path(f"{W}/customers/<uuid:pk>/", team.CustomerDetailView.as_view()),
    path(f"{W}/customers/<uuid:pk>/tickets/", team.CustomerTicketsView.as_view()),
    path(f"{W}/contacts/", team.ContactListView.as_view()),
    path(f"{W}/contacts/<uuid:pk>/", team.ContactDetailView.as_view()),
    path(f"{W}/contacts/<uuid:pk>/invite/", team.ContactInviteView.as_view()),
    path(f"{W}/desks/", team.DeskListView.as_view()),
    path(f"{W}/desks/<uuid:pk>/", team.DeskDetailView.as_view()),
    path(f"{W}/desks/<uuid:pk>/inbound-log/", team.DeskInboundLogView.as_view()),
    path(f"{W}/desks/<uuid:pk>/queues/<str:queue>/", team.QueueView.as_view()),
    path(f"{W}/tickets/", team.TicketCreateView.as_view()),
    path(f"{W}/tickets/<uuid:pk>/merge/", merge.TicketMergeView.as_view()),
    path(f"{W}/tickets/<uuid:pk>/unmerge/", merge.TicketUnmergeView.as_view()),
    path(f"{W}/issues/<uuid:issue_id>/customer-impact/", impact.IssueCustomerImpactView.as_view()),
    path(f"{W}/customer-impact/", impact.CustomerImpactListView.as_view()),
    path(f"{W}/customer-impact/counts/", impact.CustomerImpactCountsView.as_view()),
    path(f"{W}/tickets/search/", merge.TicketSearchView.as_view()),
    path(f"{W}/issues/<uuid:issue_id>/ticket/", team.IssueTicketView.as_view()),
    path(f"{W}/canned-responses/", team.CannedResponseListView.as_view()),
    path(f"{W}/canned-responses/<uuid:pk>/", team.CannedResponseDetailView.as_view()),
    # ---- SLA and escalation
    path(f"{W}/sla/calendars/", sla.CalendarListView.as_view()),
    path(f"{W}/sla/calendars/<uuid:pk>/", sla.CalendarDetailView.as_view()),
    path(f"{W}/sla/policies/", sla.PolicyListView.as_view()),
    path(f"{W}/sla/policies/<uuid:pk>/", sla.PolicyDetailView.as_view()),
    path(f"{W}/sla/defaults/", sla.DefaultsView.as_view()),
    path(f"{W}/sla/issues/", sla.IssueSLAListView.as_view()),
    path(f"{W}/tickets/<uuid:pk>/escalate/", sla.TicketEscalateView.as_view()),
    path(f"{W}/tickets/<uuid:pk>/sla/refresh/", sla.TicketSLARefreshView.as_view()),
    # ---- dashboards, reports, handover
    path(f"{W}/support-dashboard/", reports.DashboardView.as_view()),
    path(f"{W}/reports/sla-monthly/", reports.MonthlySLAReportView.as_view()),
    path(f"{W}/desks/<uuid:pk>/handover/", reports.HandoverView.as_view()),
    # ---- availability, auto-assign, incidents, CSAT
    path(f"{W}/availability/", ops.AvailabilityView.as_view()),
    path(f"{W}/desks/<uuid:pk>/auto-assign/", ops.AutoAssignView.as_view()),
    path(f"{W}/tickets/<uuid:pk>/auto-assign/", ops.TicketAutoAssignView.as_view()),
    path(f"{W}/incidents/", ops.IncidentListView.as_view()),
    path(f"{W}/incidents/<uuid:pk>/", ops.IncidentDetailView.as_view()),
    path(f"{W}/incidents/<uuid:pk>/updates/", ops.IncidentUpdateView.as_view()),
    path(f"{W}/csat/", ops.CSATSummaryView.as_view()),
    path("csat/<str:token>/", ops.CSATResponseView.as_view()),
    path(f"{W}/issues/<uuid:issue_id>/watchers/", watchers.IssueWatchersView.as_view()),
    # ---- regions and on-call
    path(f"{W}/regions/", regions.RegionListView.as_view()),
    path(f"{W}/regions/on-shift/", regions.OnShiftNowView.as_view()),
    path(f"{W}/regions/<uuid:pk>/", regions.RegionDetailView.as_view()),
    path(f"{W}/regions/<uuid:pk>/members/", regions.RegionMemberView.as_view()),
    path(f"{W}/regions/<uuid:pk>/shifts/", regions.OnCallShiftView.as_view()),
    path(f"{W}/regions/<uuid:pk>/rotation/", regions.RotationView.as_view()),
    path(f"{W}/regions/shifts/<uuid:pk>/", regions.OnCallShiftView.as_view()),
    # ---- customer boards
    path(f"{W}/customers/<uuid:pk>/boards/", boards.CustomerBoardsView.as_view()),
    # ---- knowledge base
    path(f"{W}/kb/categories/", knowledge.CategoryListView.as_view()),
    path(f"{W}/kb/categories/<uuid:pk>/", knowledge.CategoryDetailView.as_view()),
    path(f"{W}/kb/articles/", knowledge.ArticleListView.as_view()),
    path(f"{W}/kb/articles/<uuid:pk>/", knowledge.ArticleDetailView.as_view()),
    # ---- client portal
    path("portal/<uuid:contact_id>/boards/", portal.PortalBoardListView.as_view()),
    path("portal/<uuid:contact_id>/kb/", knowledge.PortalArticleListView.as_view()),
    path("portal/<uuid:contact_id>/kb/suggest/", knowledge.PortalArticleSuggestView.as_view()),
    path("portal/<uuid:contact_id>/kb/<uuid:article_id>/", knowledge.PortalArticleDetailView.as_view()),
    path("portal/me/", portal.PortalMeView.as_view()),
    path("portal/invites/<str:token>/", portal.PortalInviteView.as_view()),
    path("portal/<uuid:contact_id>/desks/", portal.PortalDeskListView.as_view()),
    path("portal/<uuid:contact_id>/tickets/", portal.PortalTicketListView.as_view()),
    path("portal/<uuid:contact_id>/tickets/<uuid:ticket_id>/", portal.PortalTicketDetailView.as_view()),
    path("portal/<uuid:contact_id>/tickets/<uuid:ticket_id>/comments/", portal.PortalCommentView.as_view()),
    path("portal/<uuid:contact_id>/tickets/<uuid:ticket_id>/attachments/", portal.PortalAttachmentView.as_view()),
    path(
        "portal/<uuid:contact_id>/tickets/<uuid:ticket_id>/attachments/<uuid:asset_id>/",
        portal.PortalAttachmentView.as_view(),
    ),
    # ---- inbound email webhook
    path("inbound/<uuid:desk_id>/", inbound.InboundEmailWebhookView.as_view()),
]
