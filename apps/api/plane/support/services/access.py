# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
The only place that decides what a client may see.

Every portal query goes through `tickets_visible_to` and `comments_visible_to`.
Keep it that way: isolation tests in tests/test_isolation.py cover these functions.
"""

from django.db.models import Q

from plane.db.models import IssueComment
from plane.support.models import CustomerContact, SupportTicket, TicketContact


def active_contact_for(user, contact_id):
    """The user's own contact record, or None. A user may be a contact in several workspaces."""
    if not user or not user.is_authenticated:
        return None
    return (
        CustomerContact.objects.filter(
            id=contact_id,
            user=user,
            is_active=True,
            deleted_at__isnull=True,
        )
        .select_related("customer", "workspace")
        .first()
    )


def tickets_visible_to(contact: CustomerContact):
    base = SupportTicket.objects.filter(
        workspace_id=contact.workspace_id,
        desk__is_enabled=True,
        desk__portal_enabled=True,
        issue__deleted_at__isnull=True,
        issue__archived_at__isnull=True,
        merged_into__isnull=True,
        deleted_at__isnull=True,
    )
    # Reporter, or an extra contact added when tickets were merged.
    own = Q(reporter=contact) | Q(
        pk__in=TicketContact.objects.filter(contact=contact, deleted_at__isnull=True).values("ticket_id")
    )
    if contact.customer_id and contact.customer.is_active and contact.can_view_organisation_tickets:
        return base.filter(own | Q(customer_id=contact.customer_id))
    return base.filter(own)


def comments_visible_to(ticket: SupportTicket):
    """Clients only ever see EXTERNAL comments (public replies)."""
    return (
        IssueComment.objects.filter(issue_id=ticket.issue_id, access="EXTERNAL", deleted_at__isnull=True)
        .select_related("actor")
        .order_by("created_at")
    )
