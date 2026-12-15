# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Django imports
from django.db import IntegrityError
from django.db.models import Case, Count, IntegerField, Q, Value, When
from django.utils import timezone

# Third party imports
from rest_framework import status
from rest_framework.response import Response

# Module imports
from plane.db.models import Issue, Project, ProjectMember
from plane.support.models import (
    CannedResponse,
    Customer,
    CustomerContact,
    CustomerInvite,
    InboundEmail,
    SupportDesk,
    SupportTicket,
    TicketChannel,
)
from plane.support.serializers import (
    CannedResponseSerializer,
    CustomerContactSerializer,
    CustomerSerializer,
    InboundEmailSerializer,
    SupportDeskSerializer,
    SupportTicketSerializer,
)
from plane.support.services.tickets import create_ticket
from plane.support.services.board_access import sync_customer
from plane.support.tasks import portal_base_url, send_customer_invite_email
from plane.support.views.base import ADMIN, SupportTeamView, paginate

CLOSED_GROUPS = ("completed", "cancelled")
PRIORITY_ORDER = ("urgent", "high", "medium", "low", "none")


def sla_q_breach_soon():
    """Open, running clocks past their warning point but not yet due."""
    now = timezone.now()
    running = Q(sla__is_paused=False)
    first = Q(first_response_at__isnull=True, sla__first_response_warn_at__lte=now, sla__first_response_due_at__gt=now)
    resolution = Q(sla__resolution_warn_at__lte=now, sla__resolution_due_at__gt=now)
    return running & (first | resolution)


def sla_q_breached():
    return Q(first_response_at__isnull=True, sla__first_response_breached_at__isnull=False) | Q(
        sla__resolution_breached_at__isnull=False
    )


def ticket_queryset(workspace):
    return SupportTicket.objects.filter(workspace=workspace, issue__deleted_at__isnull=True).select_related(
        "issue__project", "issue__state", "customer", "reporter", "desk", "sla"
    ).prefetch_related("issue__assignees")


# ---------------------------------------------------------------- customers


class CustomerListView(SupportTeamView):
    def get(self, request, slug):
        qs = Customer.objects.filter(workspace=self.workspace).annotate(
            open_tickets=Count(
                "tickets",
                filter=Q(tickets__deleted_at__isnull=True) & ~Q(tickets__issue__state__group__in=CLOSED_GROUPS),
                distinct=True,
            ),
            contact_count=Count("contacts", filter=Q(contacts__deleted_at__isnull=True), distinct=True),
        )
        search = request.query_params.get("search")
        if search:
            qs = qs.filter(Q(name__icontains=search) | Q(email_domains__icontains=search.lower()))
        if request.query_params.get("active") == "true":
            qs = qs.filter(is_active=True)
        page, meta = paginate(request, qs.order_by("name"))
        return Response({"results": CustomerSerializer(page, many=True).data, **meta})

    def post(self, request, slug):
        serializer = CustomerSerializer(data=request.data, context={"workspace_id": self.workspace.id})
        serializer.is_valid(raise_exception=True)
        try:
            customer = serializer.save(workspace=self.workspace)
        except IntegrityError:
            return Response({"name": ["A customer with this name already exists"]}, status=status.HTTP_400_BAD_REQUEST)
        return Response(CustomerSerializer(customer).data, status=status.HTTP_201_CREATED)


class CustomerDetailView(SupportTeamView):
    def _get(self, pk):
        return Customer.objects.filter(workspace=self.workspace, pk=pk).first()

    def _incidents(self, customer):
        """Major incidents that had at least one of this customer's tickets attached (past and ongoing)."""
        from plane.support.models import MajorIncident

        rows = (
            MajorIncident.objects.filter(workspace=self.workspace, tickets__customer=customer)
            .annotate(customer_tickets=Count("tickets", filter=Q(tickets__customer=customer), distinct=True))
            .order_by("-created_at")[:20]
        )
        return [
            {
                "id": str(i.id),
                "title": i.title,
                "is_resolved": i.is_resolved,
                "created_at": i.created_at,
                "ticket_count": i.customer_tickets,
            }
            for i in rows
        ]

    def get(self, request, slug, pk):
        customer = self._get(pk)
        if customer is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        contacts = CustomerContact.objects.filter(customer=customer).prefetch_related("invites")
        tickets = ticket_queryset(self.workspace).filter(customer=customer).order_by("-created_at")
        open_tickets = tickets.exclude(issue__state__group__in=CLOSED_GROUPS)
        return Response(
            {
                **CustomerSerializer(customer).data,
                "contacts": CustomerContactSerializer(contacts, many=True).data,
                "stats": {
                    "open": open_tickets.count(),
                    "total": tickets.count(),
                    "p1_open": open_tickets.filter(issue__priority="urgent").count(),
                },
                "recent_tickets": SupportTicketSerializer(tickets[:20], many=True).data,
                "incidents": self._incidents(customer),
            }
        )

    def patch(self, request, slug, pk):
        customer = self._get(pk)
        if customer is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        serializer = CustomerSerializer(customer, data=request.data, partial=True, context={"workspace_id": self.workspace.id})
        serializer.is_valid(raise_exception=True)
        try:
            serializer.save()
        except IntegrityError:
            return Response({"name": ["A customer with this name already exists"]}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serializer.data)

    def delete(self, request, slug, pk):
        if self.member.role < ADMIN:
            return Response({"error": "Only admins can delete customers"}, status=status.HTTP_403_FORBIDDEN)
        customer = self._get(pk)
        if customer is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        # Contacts of a deleted customer lose portal access immediately.
        CustomerContact.objects.filter(customer=customer).update(is_active=False)
        customer.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class CustomerTicketsView(SupportTeamView):
    """Full ticket history for one customer."""

    def get(self, request, slug, pk):
        qs = ticket_queryset(self.workspace).filter(customer_id=pk).order_by("-created_at")
        if request.query_params.get("status") == "open":
            qs = qs.exclude(issue__state__group__in=CLOSED_GROUPS)
        elif request.query_params.get("status") == "closed":
            qs = qs.filter(issue__state__group__in=CLOSED_GROUPS)
        page, meta = paginate(request, qs)
        return Response({"results": SupportTicketSerializer(page, many=True).data, **meta})


# ---------------------------------------------------------------- contacts and invites


class ContactListView(SupportTeamView):
    def get(self, request, slug):
        qs = CustomerContact.objects.filter(workspace=self.workspace).select_related("customer").prefetch_related(
            "invites"
        )
        if request.query_params.get("customer"):
            qs = qs.filter(customer_id=request.query_params["customer"])
        if request.query_params.get("unassigned") == "true":
            qs = qs.filter(customer__isnull=True)
        search = request.query_params.get("search")
        if search:
            qs = qs.filter(Q(email__icontains=search) | Q(name__icontains=search))
        page, meta = paginate(request, qs)
        return Response({"results": CustomerContactSerializer(page, many=True).data, **meta})

    def post(self, request, slug):
        serializer = CustomerContactSerializer(data=request.data, context={"workspace_id": self.workspace.id})
        serializer.is_valid(raise_exception=True)
        try:
            contact = serializer.save(workspace=self.workspace)
        except IntegrityError:
            return Response({"email": ["This contact already exists"]}, status=status.HTTP_400_BAD_REQUEST)
        if request.data.get("send_invite"):
            _create_invite(contact, request.user)
        return Response(CustomerContactSerializer(contact).data, status=status.HTTP_201_CREATED)


class ContactDetailView(SupportTeamView):
    def patch(self, request, slug, pk):
        contact = CustomerContact.objects.filter(workspace=self.workspace, pk=pk).first()
        if contact is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        old_customer = contact.customer
        serializer = CustomerContactSerializer(
            contact, data=request.data, partial=True, context={"workspace_id": self.workspace.id}
        )
        serializer.is_valid(raise_exception=True)
        try:
            serializer.save()
        except IntegrityError:
            return Response({"email": ["This contact already exists"]}, status=status.HTTP_400_BAD_REQUEST)
        if serializer.validated_data.get("is_active") is False:
            contact.invites.filter(accepted_at__isnull=True, revoked_at__isnull=True).update(revoked_at=timezone.now())
        # Board access follows the contact: active or not, and which organisation they belong to.
        for customer in {c for c in (old_customer, contact.customer) if c is not None}:
            sync_customer(customer)
        return Response(serializer.data)

    def delete(self, request, slug, pk):
        contact = CustomerContact.objects.filter(workspace=self.workspace, pk=pk).first()
        if contact is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        contact.invites.filter(accepted_at__isnull=True, revoked_at__isnull=True).update(revoked_at=timezone.now())
        contact.is_active = False
        contact.save(update_fields=["is_active", "updated_at"])
        contact.delete()
        if contact.customer_id:
            sync_customer(contact.customer)
        return Response(status=status.HTTP_204_NO_CONTENT)


def _create_invite(contact, inviter):
    contact.invites.filter(accepted_at__isnull=True, revoked_at__isnull=True).update(revoked_at=timezone.now())
    invite = CustomerInvite.objects.create(contact=contact)
    send_customer_invite_email.delay(str(invite.id), str(inviter.id))
    return invite


class ContactInviteView(SupportTeamView):
    """Send (or resend) a portal invite. Returns the link so it can also be pasted into chat."""

    def post(self, request, slug, pk):
        contact = CustomerContact.objects.filter(workspace=self.workspace, pk=pk, is_active=True).first()
        if contact is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        invite = _create_invite(contact, request.user)
        base = portal_base_url().rstrip("/")
        return Response(
            {"invite_link": f"{base}/support/invite/{invite.token}", "expires_at": invite.expires_at},
            status=status.HTTP_201_CREATED,
        )


# ---------------------------------------------------------------- desks


class DeskListView(SupportTeamView):
    write_role = ADMIN

    def get(self, request, slug):
        desks = SupportDesk.objects.filter(workspace=self.workspace).select_related("project")
        return Response(SupportDeskSerializer(desks, many=True).data)

    def post(self, request, slug):
        project = Project.objects.filter(workspace=self.workspace, pk=request.data.get("project")).first()
        if project is None:
            return Response({"project": ["Project not found"]}, status=status.HTTP_400_BAD_REQUEST)
        serializer = SupportDeskSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            desk = serializer.save(workspace=self.workspace, project=project)
        except IntegrityError:
            return Response(
                {"error": "This project is already a support desk, or the email address is in use"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(SupportDeskSerializer(desk).data, status=status.HTTP_201_CREATED)


class DeskDetailView(SupportTeamView):
    write_role = ADMIN

    def get(self, request, slug, pk):
        desk = SupportDesk.objects.filter(workspace=self.workspace, pk=pk).select_related("project").first()
        if desk is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        return Response(SupportDeskSerializer(desk).data)

    def patch(self, request, slug, pk):
        desk = SupportDesk.objects.filter(workspace=self.workspace, pk=pk).first()
        if desk is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        serializer = SupportDeskSerializer(desk, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        try:
            serializer.save()
        except IntegrityError:
            return Response({"email_address": ["Already used by another desk"]}, status=status.HTTP_400_BAD_REQUEST)
        return Response(serializer.data)


class DeskInboundLogView(SupportTeamView):
    def get(self, request, slug, pk):
        qs = InboundEmail.objects.filter(desk__workspace=self.workspace, desk_id=pk)
        page, meta = paginate(request, qs)
        return Response({"results": InboundEmailSerializer(page, many=True).data, **meta})


# ---------------------------------------------------------------- queues and tickets

QUEUES = ("unassigned", "mine", "waiting", "breach_soon", "breached", "open", "closed", "all")


class QueueView(SupportTeamView):
    """GET /desks/<id>/queues/<queue>/ — unassigned, mine, waiting, open, closed, all."""

    def get(self, request, slug, pk, queue):
        if queue not in QUEUES:
            return Response({"error": f"Unknown queue. Use one of {', '.join(QUEUES)}"}, status=400)
        desk = SupportDesk.objects.filter(workspace=self.workspace, pk=pk).first()
        if desk is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        # Respect project membership: an agent only sees desks of projects they belong to.
        if not ProjectMember.objects.filter(
            project_id=desk.project_id, member=request.user, is_active=True
        ).exists():
            return Response(status=status.HTTP_404_NOT_FOUND)

        qs = ticket_queryset(self.workspace).filter(desk=desk, merged_into__isnull=True)
        open_q = ~Q(issue__state__group__in=CLOSED_GROUPS)
        if queue == "unassigned":
            qs = qs.filter(open_q, issue__assignees__isnull=True)
        elif queue == "mine":
            qs = qs.filter(open_q, issue__assignees=request.user)
        elif queue == "waiting":
            qs = qs.filter(issue__state_id=desk.waiting_state_id) if desk.waiting_state_id else qs.none()
        elif queue == "breach_soon":
            qs = qs.filter(open_q, sla_q_breach_soon())
        elif queue == "breached":
            qs = qs.filter(open_q, sla_q_breached())
        elif queue == "open":
            qs = qs.filter(open_q)
        elif queue == "closed":
            qs = qs.filter(issue__state__group__in=CLOSED_GROUPS)

        if request.query_params.get("customer"):
            qs = qs.filter(customer_id=request.query_params["customer"])
        if request.query_params.get("priority"):
            qs = qs.filter(issue__priority__in=request.query_params["priority"].split(","))

        # Highest priority first, then oldest first (the order a support queue is worked in).
        qs = qs.distinct().annotate(
            priority_rank=Case(
                *[When(issue__priority=p, then=Value(i)) for i, p in enumerate(PRIORITY_ORDER)],
                default=Value(len(PRIORITY_ORDER)),
                output_field=IntegerField(),
            )
        ).order_by("priority_rank", "created_at")
        items, meta = paginate(request, qs, default=100, maximum=500)
        counts = {
            "unassigned": ticket_queryset(self.workspace)
            .filter(desk=desk, merged_into__isnull=True, issue__assignees__isnull=True)
            .filter(open_q)
            .count(),
            "mine": ticket_queryset(self.workspace)
            .filter(desk=desk, merged_into__isnull=True, issue__assignees=request.user)
            .filter(open_q)
            .count(),
            "waiting": ticket_queryset(self.workspace)
            .filter(desk=desk, merged_into__isnull=True, issue__state_id=desk.waiting_state_id)
            .count()
            if desk.waiting_state_id
            else 0,
            "breach_soon": ticket_queryset(self.workspace)
            .filter(desk=desk, merged_into__isnull=True)
            .filter(open_q, sla_q_breach_soon())
            .count(),
            "breached": ticket_queryset(self.workspace)
            .filter(desk=desk, merged_into__isnull=True)
            .filter(open_q, sla_q_breached())
            .count(),
        }
        return Response({"results": SupportTicketSerializer(items, many=True).data, "counts": counts, **meta})


class TicketCreateView(SupportTeamView):
    """An agent logs a ticket from a call or chat."""

    def post(self, request, slug):
        desk = SupportDesk.objects.filter(workspace=self.workspace, pk=request.data.get("desk")).first()
        if desk is None:
            return Response({"desk": ["Desk not found"]}, status=status.HTTP_400_BAD_REQUEST)
        if not request.data.get("name"):
            return Response({"name": ["Required"]}, status=status.HTTP_400_BAD_REQUEST)
        channel = request.data.get("channel", TicketChannel.PHONE)
        if channel not in (TicketChannel.PHONE, TicketChannel.CHAT, TicketChannel.AGENT, TicketChannel.EMAIL):
            return Response({"channel": ["Invalid channel"]}, status=status.HTTP_400_BAD_REQUEST)
        contact = None
        if request.data.get("contact"):
            contact = CustomerContact.objects.filter(workspace=self.workspace, pk=request.data["contact"]).first()
            if contact is None:
                return Response({"contact": ["Contact not found"]}, status=status.HTTP_400_BAD_REQUEST)
        ticket = create_ticket(
            desk=desk,
            name=request.data["name"],
            description_html=request.data.get("description_html", ""),
            contact=contact,
            channel=channel,
            actor=request.user,
            priority=request.data.get("priority"),
        )
        if contact is None and request.data.get("customer"):
            customer = Customer.objects.filter(workspace=self.workspace, pk=request.data["customer"]).first()
            if customer:
                ticket.customer = customer
                ticket.save(update_fields=["customer", "updated_at"])
        ticket = ticket_queryset(self.workspace).get(pk=ticket.pk)
        return Response(SupportTicketSerializer(ticket).data, status=status.HTTP_201_CREATED)


class IssueTicketView(SupportTeamView):
    """Support details for one work item, used by the side panel on the work item page."""

    def _customer_field_mode(self, request, issue_id):
        """Restricted field "customer" of a custom role: "hidden", "readonly" or None."""
        from plane.roles import services as custom_roles

        project_id = Issue.objects.filter(workspace=self.workspace, pk=issue_id).values_list("project_id", flat=True).first()
        return custom_roles.field_mode(request.user, project_id, "customer") if project_id else None

    def get(self, request, slug, issue_id):
        ticket = ticket_queryset(self.workspace).filter(issue_id=issue_id).first()
        if ticket is None or self._customer_field_mode(request, issue_id) == "hidden":
            return Response({"ticket": None})
        return Response({"ticket": SupportTicketSerializer(ticket).data})

    def patch(self, request, slug, issue_id):
        """Link the work item to a customer / contact (creates the support record if needed)."""
        issue = Issue.objects.filter(workspace=self.workspace, pk=issue_id).first()
        if issue is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        from plane.roles import services as custom_roles

        custom_roles.require_field(request.user, issue.project_id, "customer")
        desk = SupportDesk.objects.filter(project_id=issue.project_id).first()
        if desk is None:
            return Response({"error": "This project is not a support desk"}, status=status.HTTP_400_BAD_REQUEST)
        ticket, _ = SupportTicket.objects.get_or_create(
            issue=issue, defaults={"desk": desk, "workspace": self.workspace}
        )
        if "contact" in request.data:
            contact = (
                CustomerContact.objects.filter(workspace=self.workspace, pk=request.data["contact"]).first()
                if request.data["contact"]
                else None
            )
            ticket.reporter = contact
            if contact and contact.customer_id:
                ticket.customer_id = contact.customer_id
        if "customer" in request.data:
            ticket.customer = (
                Customer.objects.filter(workspace=self.workspace, pk=request.data["customer"]).first()
                if request.data["customer"]
                else None
            )
        ticket.save()
        ticket = ticket_queryset(self.workspace).get(pk=ticket.pk)
        return Response({"ticket": SupportTicketSerializer(ticket).data})


# ---------------------------------------------------------------- canned responses


class CannedResponseListView(SupportTeamView):
    def get(self, request, slug):
        qs = CannedResponse.objects.filter(workspace=self.workspace)
        if request.query_params.get("desk"):
            qs = qs.filter(Q(desk_id=request.query_params["desk"]) | Q(desk__isnull=True))
        return Response(CannedResponseSerializer(qs, many=True).data)

    def post(self, request, slug):
        serializer = CannedResponseSerializer(data=request.data, context={"workspace_id": self.workspace.id})
        serializer.is_valid(raise_exception=True)
        serializer.save(workspace=self.workspace)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class CannedResponseDetailView(SupportTeamView):
    def patch(self, request, slug, pk):
        obj = CannedResponse.objects.filter(workspace=self.workspace, pk=pk).first()
        if obj is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        serializer = CannedResponseSerializer(
            obj, data=request.data, partial=True, context={"workspace_id": self.workspace.id}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def delete(self, request, slug, pk):
        CannedResponse.objects.filter(workspace=self.workspace, pk=pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
