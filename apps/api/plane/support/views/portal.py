# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
Client portal API. Clients are signed-in users with an active CustomerContact.

Rules (tested in tests/test_isolation.py):
  * every lookup is scoped through services.access, never by a raw id alone;
  * a missing or foreign object always answers 404, never 403, so ids cannot be probed;
  * clients only see EXTERNAL comments and attachments flagged client_visible.
"""

# Django imports
from django.db.models import Q
from django.http import HttpResponseRedirect
from django.utils import timezone

# Third party imports
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

# Module imports
from plane.authentication.session import BaseSessionAuthentication
from plane.db.models import FileAsset
from plane.settings.storage import S3Storage
from plane.support.services.board_access import sync_customer
from plane.support.models import CustomerBoard, CustomerContact, CustomerInvite, SupportDesk, TicketChannel, TicketContact
from plane.support.serializers import (
    PortalCommentCreateSerializer,
    PortalCommentSerializer,
    PortalTicketCreateSerializer,
    PortalTicketDetailSerializer,
    PortalTicketSerializer,
)
from plane.support.services.access import active_contact_for, comments_visible_to, tickets_visible_to
from plane.support.services.attachments import store_attachment
from plane.support.services.tickets import add_customer_reply, create_ticket
from plane.support.views.base import paginate

NOT_FOUND = Response({"error": "Not found"}, status=status.HTTP_404_NOT_FOUND)
CLOSED_GROUPS = ("completed", "cancelled")


class PortalView(APIView):
    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [IsAuthenticated]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.contact = None
        contact_id = kwargs.get("contact_id")
        if contact_id:
            self.contact = active_contact_for(request.user, contact_id)

    def portal_desks(self):
        return SupportDesk.objects.filter(
            workspace_id=self.contact.workspace_id, is_enabled=True, portal_enabled=True
        ).select_related("project")

    def touch(self):
        CustomerContact.objects.filter(pk=self.contact.pk).update(last_seen_at=timezone.now())


class PortalMeView(PortalView):
    """Which organisations this user can raise tickets for."""

    def get(self, request):
        contacts = CustomerContact.objects.filter(user=request.user, is_active=True).select_related(
            "customer", "workspace"
        )
        return Response(
            [
                {
                    "contact_id": str(c.id),
                    "name": c.name,
                    "email": c.email,
                    "workspace_name": c.workspace.name,
                    "workspace_logo": c.workspace.logo_url if hasattr(c.workspace, "logo_url") else None,
                    "organisation": c.customer.name if c.customer and c.customer.is_active else None,
                    "can_view_organisation_tickets": bool(c.customer_id and c.can_view_organisation_tickets),
                }
                for c in contacts
            ]
        )


class PortalInviteView(APIView):
    """
    GET  (anyone with the link): what the invite is for, so the landing page can greet the client
         and pre-fill their email for the one-time-code sign in.
    POST (signed in): accept it. The signed-in email must match the invited email.
    """

    authentication_classes = [BaseSessionAuthentication]
    permission_classes = [AllowAny]

    def _invite(self, token):
        return (
            CustomerInvite.objects.filter(token=token).select_related("contact__customer", "contact__workspace").first()
        )

    def get(self, request, token):
        invite = self._invite(token)
        if invite is None or not invite.is_usable or not invite.contact.is_active:
            return Response({"valid": False}, status=status.HTTP_404_NOT_FOUND)
        contact = invite.contact
        return Response(
            {
                "valid": True,
                "email": contact.email,
                "name": contact.name,
                "workspace_name": contact.workspace.name,
                "organisation": contact.customer.name if contact.customer else None,
                "expires_at": invite.expires_at,
            }
        )

    def post(self, request, token):
        if not request.user or not request.user.is_authenticated:
            return Response({"error": "Sign in first"}, status=status.HTTP_401_UNAUTHORIZED)
        invite = self._invite(token)
        if invite is None or not invite.is_usable or not invite.contact.is_active:
            return Response({"error": "This invite is no longer valid"}, status=status.HTTP_404_NOT_FOUND)
        contact = invite.contact
        if (request.user.email or "").strip().lower() != contact.email:
            return Response(
                {"error": f"This invite is for {contact.email}. Sign in with that address."},
                status=status.HTTP_403_FORBIDDEN,
            )
        contact.user = request.user
        contact.last_seen_at = timezone.now()
        contact.save(update_fields=["user", "last_seen_at", "updated_at"])
        invite.accepted_at = timezone.now()
        invite.save(update_fields=["accepted_at", "updated_at"])
        # Their own boards (linked to their organisation only) open to them as a Guest; nothing else does.
        if contact.customer_id:
            sync_customer(contact.customer)
        # The client is a portal-only user; skip Plane's workspace onboarding for them.
        profile = getattr(request.user, "profile", None)
        if profile is not None and not profile.is_onboarded:
            profile.is_onboarded = True
            profile.save(update_fields=["is_onboarded"])
        return Response({"contact_id": str(contact.id)})


class PortalDeskListView(PortalView):
    def get(self, request, contact_id):
        if self.contact is None:
            return NOT_FOUND
        return Response(
            [{"id": str(d.id), "name": d.display_name or d.project.name} for d in self.portal_desks()]
        )


class PortalBoardListView(PortalView):
    """The boards of this client's organisation, each with the tickets this client may see on it."""

    def get(self, request, contact_id):
        if self.contact is None:
            return NOT_FOUND
        customer = self.contact.customer
        if customer is None or not customer.is_active:
            return Response([])
        boards = CustomerBoard.objects.filter(customer=customer).select_related("project")
        visible = tickets_visible_to(self.contact).select_related("issue__state", "issue__project")
        out = []
        for board in boards:
            rows = list(
                visible.filter(issue__project_id=board.project_id).select_related("desk").order_by("-issue__updated_at")
            )
            open_rows = [t for t in rows if t.issue.state.group not in CLOSED_GROUPS]
            out.append(
                {
                    "id": str(board.project_id),
                    "name": board.project.name,
                    "identifier": board.project.identifier,
                    "open_count": len(open_rows),
                    "total_count": len(rows),
                    "tickets": [
                        {
                            "id": str(t.id),
                            "key": f"{board.project.identifier}-{t.issue.sequence_id}",
                            "title": t.issue.name,
                            "state": PortalTicketSerializer(t).get_status(t),  # simple client-facing status
                            "state_group": t.issue.state.group,
                            "updated_at": t.issue.updated_at,
                        }
                        for t in rows[:10]
                    ],
                }
            )
        return Response(out)


class PortalTicketListView(PortalView):
    def get(self, request, contact_id):
        if self.contact is None:
            return NOT_FOUND
        self.touch()
        qs = tickets_visible_to(self.contact).select_related(
            "issue__project", "issue__state", "reporter", "desk"
        )
        if request.query_params.get("scope") == "mine":
            # Tickets the contact reported or is cc'd on (extra contact, e.g. after a merge).
            qs = qs.filter(
                Q(reporter=self.contact)
                | Q(pk__in=TicketContact.objects.filter(contact=self.contact, deleted_at__isnull=True).values("ticket_id"))
            )
        state = request.query_params.get("status")
        if state == "open":
            qs = qs.exclude(issue__state__group__in=CLOSED_GROUPS)
        elif state == "closed":
            qs = qs.filter(issue__state__group__in=CLOSED_GROUPS)
        search = request.query_params.get("search")
        if search:
            qs = qs.filter(issue__name__icontains=search)
        page, meta = paginate(request, qs.order_by("-issue__updated_at"))
        data = PortalTicketSerializer(page, many=True, context={"contact": self.contact}).data
        return Response({"results": data, **meta})

    def post(self, request, contact_id):
        if self.contact is None:
            return NOT_FOUND
        serializer = PortalTicketCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        desk = self.portal_desks().filter(pk=serializer.validated_data["desk"]).first()
        if desk is None:
            return Response({"desk": ["Not found"]}, status=status.HTTP_400_BAD_REQUEST)
        ticket = create_ticket(
            desk=desk,
            name=serializer.validated_data["title"],
            description_html=serializer.validated_data.get("description_html", ""),
            contact=self.contact,
            channel=TicketChannel.PORTAL,
            actor=request.user,
            priority=serializer.validated_data.get("priority"),
        )
        ticket = tickets_visible_to(self.contact).select_related("issue__project", "issue__state", "desk").get(
            pk=ticket.pk
        )
        return Response(
            PortalTicketDetailSerializer(ticket, context={"contact": self.contact}).data,
            status=status.HTTP_201_CREATED,
        )


class PortalTicketDetailView(PortalView):
    def get(self, request, contact_id, ticket_id):
        if self.contact is None:
            return NOT_FOUND
        ticket = (
            tickets_visible_to(self.contact)
            .select_related("issue__project", "issue__state", "reporter", "desk")
            .filter(pk=ticket_id)
            .first()
        )
        if ticket is None:
            return NOT_FOUND
        self.touch()
        comments = list(comments_visible_to(ticket))
        contact_ids = {c.external_id for c in comments if c.external_source == "support_customer"}
        contacts_by_id = {
            str(c.id): c for c in CustomerContact.objects.filter(workspace_id=self.contact.workspace_id, id__in=contact_ids)
        }
        attachments = FileAsset.objects.filter(
            issue_id=ticket.issue_id,
            entity_type=FileAsset.EntityTypeContext.ISSUE_ATTACHMENT,
            is_deleted=False,
            is_uploaded=True,
            attributes__client_visible=True,
        ).order_by("created_at")
        return Response(
            {
                **PortalTicketDetailSerializer(ticket, context={"contact": self.contact}).data,
                "comments": PortalCommentSerializer(
                    comments, many=True, context={"contacts_by_id": contacts_by_id}
                ).data,
                "attachments": [
                    {
                        "id": str(a.id),
                        "name": a.attributes.get("name"),
                        "size": a.size,
                        "type": a.attributes.get("type"),
                        "created_at": a.created_at,
                    }
                    for a in attachments
                ],
            }
        )


class PortalCommentView(PortalView):
    def post(self, request, contact_id, ticket_id):
        if self.contact is None:
            return NOT_FOUND
        ticket = tickets_visible_to(self.contact).select_related("issue__state", "desk").filter(pk=ticket_id).first()
        if ticket is None:
            return NOT_FOUND
        serializer = PortalCommentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        parent_id = serializer.validated_data.get("parent")
        if parent_id:
            # A reply goes under a public comment of this ticket; reply-to-reply attaches to the top-level comment.
            parent = comments_visible_to(ticket).filter(pk=parent_id).first()
            if parent is None:
                return Response({"parent": ["Not found"]}, status=status.HTTP_400_BAD_REQUEST)
            parent_id = parent.parent_id or parent.id
        comment = add_customer_reply(
            ticket=ticket,
            contact=self.contact,
            body_html=serializer.validated_data["body_html"],
            actor=request.user,
            parent_id=parent_id,
        )
        return Response(
            PortalCommentSerializer(comment, context={"contacts_by_id": {str(self.contact.id): self.contact}}).data,
            status=status.HTTP_201_CREATED,
        )


class PortalAttachmentView(PortalView):
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, contact_id, ticket_id):
        if self.contact is None:
            return NOT_FOUND
        ticket = tickets_visible_to(self.contact).select_related("issue").filter(pk=ticket_id).first()
        if ticket is None:
            return NOT_FOUND
        upload = request.FILES.get("file")
        if upload is None:
            return Response({"file": ["Required"]}, status=status.HTTP_400_BAD_REQUEST)
        asset = store_attachment(
            ticket=ticket,
            filename=upload.name,
            content_type=upload.content_type,
            data=upload.read(),
            user=request.user,
        )
        if asset is None:
            return Response({"file": ["Upload failed or file too large"]}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"id": str(asset.id), "name": asset.attributes.get("name")}, status=status.HTTP_201_CREATED)

    def get(self, request, contact_id, ticket_id, asset_id=None):
        """Redirect to a short-lived download link."""
        if self.contact is None or asset_id is None:
            return NOT_FOUND
        ticket = tickets_visible_to(self.contact).filter(pk=ticket_id).first()
        if ticket is None:
            return NOT_FOUND
        asset = FileAsset.objects.filter(
            pk=asset_id,
            issue_id=ticket.issue_id,
            is_deleted=False,
            attributes__client_visible=True,
        ).first()
        if asset is None:
            return NOT_FOUND
        url = S3Storage(request=request).generate_presigned_url(
            object_name=asset.asset.name,
            disposition="attachment",
            filename=asset.attributes.get("name"),
        )
        return HttpResponseRedirect(url)
