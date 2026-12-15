# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Agent availability, auto-assignment, major incidents and CSAT."""

# Python imports
from datetime import timedelta
from html import escape

# Django imports
from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone

# Third party imports
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

# Module imports
from plane.db.models import IssueAssignee, IssueComment, ProjectMember, WorkspaceMember
from plane.support.models import (
    AgentAvailability,
    AgentStatus,
    AutoAssignSetting,
    CSATSurvey,
    IncidentUpdate,
    MajorIncident,
    SupportDesk,
)
from plane.support.services.assignment import auto_assign
from plane.support.services.tickets import sanitize_html
from plane.support.views.base import ADMIN, SupportTeamView
from plane.support.views.team import CLOSED_GROUPS, ticket_queryset
from plane.support.services.assignment import not_an_agent


# ---------------------------------------------------------------- availability


def availability_payload(user, row):
    return {
        "user": str(user.id),
        "name": user.display_name or user.email,
        "status": row.status if row else AgentStatus.AVAILABLE.value,
        "skills": row.skills if row else [],
        "max_open_tickets": row.max_open_tickets if row else 15,
        "configured": row is not None,
    }


class AvailabilityView(SupportTeamView):
    """GET lists agents; PATCH changes your own status and skills (admins can pass `user`)."""

    def get(self, request, slug):
        members = (
            WorkspaceMember.objects.filter(workspace=self.workspace, is_active=True, role__gte=15)
            .exclude(not_an_agent("member__"))
            .select_related("member")
        )
        rows = {r.user_id: r for r in AgentAvailability.objects.filter(workspace=self.workspace)}
        return Response([availability_payload(m.member, rows.get(m.member_id)) for m in members])

    def patch(self, request, slug):
        target = request.user
        if request.data.get("user") and str(request.data["user"]) != str(request.user.id):
            if self.member.role < ADMIN:
                return Response({"error": "Only admins can change someone else"}, status=status.HTTP_403_FORBIDDEN)
            member = WorkspaceMember.objects.filter(
                workspace=self.workspace, member_id=request.data["user"], is_active=True
            ).select_related("member").first()
            if member is None:
                return Response(status=status.HTTP_404_NOT_FOUND)
            target = member.member
        row, _ = AgentAvailability.objects.get_or_create(workspace=self.workspace, user=target)
        if "status" in request.data:
            if request.data["status"] not in AgentStatus.values:
                return Response({"status": ["Use available, busy or offline"]}, status=status.HTTP_400_BAD_REQUEST)
            row.status = request.data["status"]
        if "skills" in request.data:
            skills = request.data["skills"]
            if not isinstance(skills, list) or not all(isinstance(s, str) for s in skills):
                return Response({"skills": ["Send a list of names"]}, status=status.HTTP_400_BAD_REQUEST)
            row.skills = sorted({s.strip().lower()[:64] for s in skills if s.strip()})
        if "max_open_tickets" in request.data:
            try:
                row.max_open_tickets = max(int(request.data["max_open_tickets"]), 1)
            except (TypeError, ValueError):
                return Response({"max_open_tickets": ["Must be a number"]}, status=status.HTTP_400_BAD_REQUEST)
        row.save()
        return Response(availability_payload(target, row))


class AutoAssignView(SupportTeamView):
    write_role = ADMIN

    def get(self, request, slug, pk):
        desk = SupportDesk.objects.filter(workspace=self.workspace, pk=pk).first()
        if desk is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        row = AutoAssignSetting.objects.filter(desk=desk).first()
        return Response({"is_enabled": bool(row and row.is_enabled)})

    def patch(self, request, slug, pk):
        desk = SupportDesk.objects.filter(workspace=self.workspace, pk=pk).first()
        if desk is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        row, _ = AutoAssignSetting.objects.get_or_create(desk=desk)
        row.is_enabled = bool(request.data.get("is_enabled"))
        row.save()
        return Response({"is_enabled": row.is_enabled})


class TicketAutoAssignView(SupportTeamView):
    def post(self, request, slug, pk):
        ticket = ticket_queryset(self.workspace).filter(pk=pk).first()
        if ticket is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        # Works even when the desk-wide switch is off: an agent asked for it.
        from plane.support.services.assignment import pick_agent
        from plane.db.models import IssueAssignee

        if IssueAssignee.objects.filter(issue_id=ticket.issue_id).exists():
            return Response({"error": "Already assigned"}, status=status.HTTP_400_BAD_REQUEST)
        user = pick_agent(ticket)
        if user is None:
            return Response({"error": "Nobody is available"}, status=status.HTTP_400_BAD_REQUEST)
        IssueAssignee.objects.create(
            issue=ticket.issue, assignee=user, project_id=ticket.issue.project_id, workspace_id=ticket.workspace_id
        )
        return Response({"assignee": str(user.id), "name": user.display_name or user.email})


# ---------------------------------------------------------------- major incidents


def incident_payload(inc, detail=False):
    data = {
        "id": str(inc.id),
        "desk": str(inc.desk_id),
        "title": inc.title,
        "issue": str(inc.issue_id) if inc.issue_id else None,
        "is_resolved": inc.is_resolved,
        "resolved_at": inc.resolved_at,
        "ticket_count": inc.tickets.count(),
        "created_at": inc.created_at,
    }
    if detail:
        data["tickets"] = [
            {"id": str(t.id), "key": f"{t.issue.project.identifier}-{t.issue.sequence_id}", "name": t.issue.name,
             "customer_name": t.customer.name if t.customer else None}
            for t in inc.tickets.select_related("issue__project", "customer")
        ]
        data["updates"] = [
            {"id": str(u.id), "body": u.body, "ticket_count": u.ticket_count, "created_at": u.created_at,
             "author": (u.author.display_name or u.author.email) if u.author else ""}
            for u in inc.updates.select_related("author")
        ]
    return data


class IncidentListView(SupportTeamView):
    def get(self, request, slug):
        qs = MajorIncident.objects.filter(workspace=self.workspace)
        if request.query_params.get("desk"):
            qs = qs.filter(desk_id=request.query_params["desk"])
        return Response([incident_payload(i) for i in qs])

    @transaction.atomic
    def post(self, request, slug):
        desk = SupportDesk.objects.filter(workspace=self.workspace, pk=request.data.get("desk")).first()
        title = str(request.data.get("title", "")).strip()
        if desk is None or not title:
            return Response({"error": "A desk and a title are required"}, status=status.HTTP_400_BAD_REQUEST)
        inc = MajorIncident.objects.create(desk=desk, workspace=self.workspace, title=title[:255])
        tickets = ticket_queryset(self.workspace).filter(pk__in=request.data.get("tickets", []), desk=desk)
        inc.tickets.add(*tickets)
        return Response(incident_payload(inc, detail=True), status=status.HTTP_201_CREATED)


class IncidentDetailView(SupportTeamView):
    def _get(self, pk):
        return MajorIncident.objects.filter(workspace=self.workspace, pk=pk).first()

    def get(self, request, slug, pk):
        inc = self._get(pk)
        return Response(incident_payload(inc, detail=True)) if inc else Response(status=status.HTTP_404_NOT_FOUND)

    @transaction.atomic
    def patch(self, request, slug, pk):
        inc = self._get(pk)
        if inc is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        if "title" in request.data and str(request.data["title"]).strip():
            inc.title = str(request.data["title"]).strip()[:255]
        if "is_resolved" in request.data:
            resolved = bool(request.data["is_resolved"])
            if resolved and not inc.is_resolved:
                inc.resolved_at = timezone.now()
                from plane.statuspage.notify import queue

                queue(inc.id, "resolved")
            elif not resolved:
                inc.resolved_at = None
            inc.is_resolved = resolved
        inc.save()
        pool = ticket_queryset(self.workspace).filter(desk=inc.desk)
        if request.data.get("add_tickets"):
            inc.tickets.add(*pool.filter(pk__in=request.data["add_tickets"]))
        if request.data.get("remove_tickets"):
            inc.tickets.remove(*pool.filter(pk__in=request.data["remove_tickets"]))
        return Response(incident_payload(inc, detail=True))


class IncidentUpdateView(SupportTeamView):
    """Post an update: it is written as a public reply on every linked open ticket (and so emailed)."""

    @transaction.atomic
    def post(self, request, slug, pk):
        inc = MajorIncident.objects.filter(workspace=self.workspace, pk=pk).first()
        body = str(request.data.get("body", "")).strip()
        if inc is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        if not body:
            return Response({"body": ["Required"]}, status=status.HTTP_400_BAD_REQUEST)
        count = 0
        html = sanitize_html(f"<p><strong>Incident update:</strong> {escape(body)}</p>")
        for ticket in inc.tickets.select_related("issue", "reporter").exclude(issue__state__group__in=CLOSED_GROUPS):
            comment = IssueComment(
                issue=ticket.issue,
                project_id=ticket.issue.project_id,
                workspace_id=ticket.issue.workspace_id,
                comment_html=html,
                access="EXTERNAL",
                actor=request.user,
            )
            comment.save(created_by_id=request.user.id)
            count += 1
        update = IncidentUpdate.objects.create(incident=inc, body=body[:5000], author=request.user, ticket_count=count)
        from plane.statuspage.notify import queue

        queue(inc.id, "update", update.id)
        return Response(
            {"id": str(update.id), "ticket_count": count, "created_at": update.created_at}, status=status.HTTP_201_CREATED
        )


# ---------------------------------------------------------------- CSAT


class CSATSummaryView(SupportTeamView):
    """Scores overall and grouped per agent, desk and client. ?desk= filters; ?days= limits the window."""

    def get(self, request, slug):
        rows = CSATSurvey.objects.filter(ticket__workspace=self.workspace, rating__isnull=False)
        if request.query_params.get("desk"):
            rows = rows.filter(ticket__desk_id=request.query_params["desk"])
        try:
            days = int(request.query_params.get("days", 0))
        except ValueError:
            days = 0
        if days > 0:
            rows = rows.filter(responded_at__gte=timezone.now() - timedelta(days=days))
        rows = rows.select_related("ticket__desk__project", "ticket__customer", "ticket__issue")
        surveys = list(rows.order_by("-responded_at"))
        assignees = {}
        for issue_id, name in IssueAssignee.objects.filter(
            issue_id__in=[s.ticket.issue_id for s in surveys]
        ).values_list("issue_id", "assignee__display_name"):
            assignees.setdefault(issue_id, []).append(name)

        def stats(rs):
            ratings = [r.rating for r in rs]
            return {
                "responses": len(ratings),
                "average": round(sum(ratings) / len(ratings), 2) if ratings else None,
                "satisfied_percent": round(100 * sum(1 for r in ratings if r >= 4) / len(ratings), 1) if ratings else None,
            }

        def grouped(keyer):
            buckets = {}
            for s in surveys:
                for key in keyer(s):
                    buckets.setdefault(key, []).append(s)
            out = [{"name": k, **stats(v)} for k, v in buckets.items()]
            return sorted(out, key=lambda r: (-r["responses"], r["name"]))

        return Response(
            {
                **stats(surveys),
                "by_agent": grouped(lambda s: assignees.get(s.ticket.issue_id) or ["Unassigned"]),
                "by_desk": grouped(lambda s: [s.ticket.desk.display_name or s.ticket.desk.project.name]),
                "by_client": grouped(lambda s: [s.ticket.customer.name if s.ticket.customer else "No organisation"]),
                "recent": [
                    {"ticket": str(s.ticket_id), "rating": s.rating, "comment": s.comment, "responded_at": s.responded_at,
                     "title": s.ticket.issue.name,
                     "client": s.ticket.customer.name if s.ticket.customer else None}
                    for s in surveys[:20]
                ],
            }
        )


PAGE = (
    "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
    "<title>How did we do?</title><body style=\"font-family:-apple-system,Segoe UI,Roboto,sans-serif;max-width:420px;"
    "margin:15vh auto;padding:0 20px;color:#1f2328\">{}</body>"
)


class CSATResponseView(APIView):
    """Public survey page reached from the email link; the unguessable token is the only credential."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def _survey(self, token):
        return CSATSurvey.objects.filter(token=token).select_related("ticket__issue").first()

    def _html(self, body, code=200):
        return HttpResponse(PAGE.format(body), status=code, content_type="text/html")

    def get(self, request, token):
        survey = self._survey(token)
        if survey is None:
            return self._html("<h2>This link is not valid</h2>", 404)
        if survey.responded_at:
            return self._html("<h2>Thank you</h2><p>We already have your answer.</p>")
        stars = "".join(
            f"<label style='margin-right:10px'><input type=radio name=rating value={i} required> {i}</label>"
            for i in range(1, 6)
        )
        return self._html(
            f"<h2>How did we do?</h2><p>{escape(survey.ticket.issue.name)}</p>"
            "<form method=post><p>1 = poor, 5 = excellent</p>"
            f"<p>{stars}</p><p><textarea name=comment rows=4 style='width:100%' placeholder='Anything to add?'></textarea></p>"
            "<button type=submit>Send</button></form>"
        )

    def post(self, request, token):
        survey = self._survey(token)
        if survey is None:
            return self._html("<h2>This link is not valid</h2>", 404)
        if survey.responded_at:
            return self._html("<h2>Thank you</h2><p>We already have your answer.</p>")
        try:
            rating = int(request.data.get("rating"))
        except (TypeError, ValueError):
            rating = 0
        if not 1 <= rating <= 5:
            return self._html("<h2>Pick a rating from 1 to 5</h2>", 400)
        survey.rating = rating
        survey.comment = str(request.data.get("comment", ""))[:2000]
        survey.responded_at = timezone.now()
        survey.save(update_fields=["rating", "comment", "responded_at", "updated_at"])
        return self._html("<h2>Thank you</h2><p>Your feedback was recorded.</p>")
