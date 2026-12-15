# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
Support desk data model.

Clients (customer contacts) are ordinary Plane users who are *not* workspace
members. Everything a client can see is reached through `SupportTicket`, which
ties a work item to one customer organisation. The portal API only ever reads
through these tables, so a client can never reach another organisation's data
through Plane's normal workspace endpoints.
"""

# Python imports
import secrets
from datetime import time, timedelta

# Django imports
from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.utils import timezone

# Module imports
from plane.db.models import BaseModel


class SLATier(models.TextChoices):
    STANDARD = "standard", "Standard"
    PREMIUM = "premium", "Premium"
    ENTERPRISE = "enterprise", "Enterprise"


class TicketChannel(models.TextChoices):
    PORTAL = "portal", "Client portal"
    EMAIL = "email", "Email"
    PHONE = "phone", "Phone"
    CHAT = "chat", "Chat"
    AGENT = "agent", "Logged by agent"


# Plane's priorities shown to the support team as P1–P4.
PRIORITY_LABELS = {
    "urgent": "P1",
    "high": "P2",
    "medium": "P3",
    "low": "P4",
    "none": "Unset",
}


def default_invite_expiry():
    return timezone.now() + timedelta(days=14)


def new_invite_token():
    return secrets.token_urlsafe(32)


class Customer(BaseModel):
    """A client organisation."""

    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="support_customers")
    name = models.CharField(max_length=255)
    # Senders from these domains are matched to this customer automatically.
    email_domains = ArrayField(models.CharField(max_length=255), default=list, blank=True)
    sla_tier = models.CharField(max_length=32, choices=SLATier.choices, default=SLATier.STANDARD)
    contract_reference = models.CharField(max_length=255, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    external_id = models.CharField(max_length=255, blank=True, null=True)
    is_active = models.BooleanField(default=True)
    # Support region that looks after this customer: new tickets go to its on-call agent first.
    region = models.ForeignKey("support.Region", on_delete=models.SET_NULL, null=True, blank=True, related_name="customers")

    class Meta:
        db_table = "support_customers"
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "name"],
                condition=models.Q(deleted_at__isnull=True),
                name="support_customer_unique_name_per_workspace",
            )
        ]

    def __str__(self):
        return self.name


class CustomerContact(BaseModel):
    """A person at a client organisation. Becomes linked to a User once they sign in."""

    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="support_contacts")
    customer = models.ForeignKey(
        Customer, on_delete=models.CASCADE, related_name="contacts", null=True, blank=True
    )
    email = models.EmailField()
    name = models.CharField(max_length=255, blank=True, default="")
    phone = models.CharField(max_length=64, blank=True, default="")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="support_contacts",
    )
    # Organisation admins see every ticket of their organisation; others see their own.
    can_view_organisation_tickets = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "support_customer_contacts"
        ordering = ("name", "email")
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "email"],
                condition=models.Q(deleted_at__isnull=True),
                name="support_contact_unique_email_per_workspace",
            )
        ]

    def save(self, *args, **kwargs):
        self.email = (self.email or "").strip().lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name or self.email


class CustomerInvite(BaseModel):
    """A one-time link that lets a contact into the portal without any other setup."""

    contact = models.ForeignKey(CustomerContact, on_delete=models.CASCADE, related_name="invites")
    token = models.CharField(max_length=128, unique=True, default=new_invite_token)
    expires_at = models.DateTimeField(default=default_invite_expiry)
    accepted_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "support_customer_invites"
        ordering = ("-created_at",)

    @property
    def is_usable(self):
        return self.accepted_at is None and self.revoked_at is None and self.expires_at > timezone.now()


class SupportDesk(BaseModel):
    """Turns a project into a support desk: portal, email intake and queue settings."""

    project = models.OneToOneField("db.Project", on_delete=models.CASCADE, related_name="support_desk")
    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="support_desks")
    is_enabled = models.BooleanField(default=True)
    portal_enabled = models.BooleanField(default=True)
    # Name clients see in the portal and in emails.
    display_name = models.CharField(max_length=255, blank=True, default="")
    # State used while the team waits for the client; a client reply moves the ticket to `reopen_state`.
    waiting_state = models.ForeignKey(
        "db.State", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    reopen_state = models.ForeignKey("db.State", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    default_priority = models.CharField(max_length=30, default="medium")
    # Inbound email
    email_address = models.EmailField(blank=True, null=True, unique=True)
    imap_host = models.CharField(max_length=255, blank=True, default="")
    imap_port = models.IntegerField(default=993)
    imap_username = models.CharField(max_length=255, blank=True, default="")
    imap_password_encrypted = models.TextField(blank=True, default="")
    imap_folder = models.CharField(max_length=255, blank=True, default="INBOX")
    imap_use_ssl = models.BooleanField(default=True)
    # Shared secret for the HTTP inbound-email webhook (for mail providers that POST raw MIME).
    inbound_webhook_secret = models.CharField(max_length=128, default=new_invite_token)
    # Unknown senders: create a contact without an organisation (True) or ignore the message (False).
    accept_unknown_senders = models.BooleanField(default=True)

    class Meta:
        db_table = "support_desks"

    def __str__(self):
        return self.display_name or str(self.project_id)


class SupportTicket(BaseModel):
    """Support data attached to a work item."""

    issue = models.OneToOneField("db.Issue", on_delete=models.CASCADE, related_name="support_ticket")
    desk = models.ForeignKey(SupportDesk, on_delete=models.CASCADE, related_name="tickets")
    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="support_tickets")
    customer = models.ForeignKey(
        Customer, on_delete=models.SET_NULL, null=True, blank=True, related_name="tickets"
    )
    reporter = models.ForeignKey(
        CustomerContact, on_delete=models.SET_NULL, null=True, blank=True, related_name="reported_tickets"
    )
    channel = models.CharField(max_length=16, choices=TicketChannel.choices, default=TicketChannel.AGENT)
    first_response_at = models.DateTimeField(null=True, blank=True)
    last_customer_activity_at = models.DateTimeField(null=True, blank=True)
    last_agent_activity_at = models.DateTimeField(null=True, blank=True)
    # Root Message-ID of the email conversation, used to thread replies.
    email_thread_id = models.CharField(max_length=998, blank=True, default="", db_index=True)
    merged_into = models.ForeignKey(
        "self", on_delete=models.SET_NULL, null=True, blank=True, related_name="merged_tickets"
    )
    escalation_level = models.CharField(max_length=16, default="l1")

    class Meta:
        db_table = "support_tickets"
        indexes = [
            models.Index(fields=["workspace", "customer"], name="support_ticket_customer_idx"),
            models.Index(fields=["desk", "reporter"], name="support_ticket_reporter_idx"),
        ]


class TicketContact(BaseModel):
    """An extra customer contact on a ticket (for example the reporter of a ticket that was merged into it).

    They see the ticket in the portal like the reporter does and are copied on public replies.
    """

    ticket = models.ForeignKey(SupportTicket, on_delete=models.CASCADE, related_name="extra_contacts")
    contact = models.ForeignKey(CustomerContact, on_delete=models.CASCADE, related_name="shared_tickets")
    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="+")

    class Meta:
        db_table = "support_ticket_contacts"
        constraints = [
            models.UniqueConstraint(
                fields=["ticket", "contact"],
                condition=models.Q(deleted_at__isnull=True),
                name="support_ticket_contact_unique",
            )
        ]


class InboundEmailStatus(models.TextChoices):
    CREATED_TICKET = "created_ticket", "Created ticket"
    ADDED_REPLY = "added_reply", "Added reply"
    IGNORED_AUTOREPLY = "ignored_autoreply", "Ignored auto-reply"
    IGNORED_UNKNOWN_SENDER = "ignored_unknown_sender", "Ignored unknown sender"
    DUPLICATE = "duplicate", "Duplicate"
    FAILED = "failed", "Failed"


class InboundEmail(BaseModel):
    """Log of every email the desk received, for auditing and de-duplication."""

    desk = models.ForeignKey(SupportDesk, on_delete=models.CASCADE, related_name="inbound_emails")
    message_id = models.CharField(max_length=998)
    from_address = models.EmailField(blank=True, default="")
    subject = models.CharField(max_length=998, blank=True, default="")
    status = models.CharField(max_length=32, choices=InboundEmailStatus.choices)
    ticket = models.ForeignKey(SupportTicket, on_delete=models.SET_NULL, null=True, blank=True, related_name="emails")
    error = models.TextField(blank=True, default="")

    class Meta:
        db_table = "support_inbound_emails"
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(fields=["desk", "message_id"], name="support_inbound_email_unique_message")
        ]


class OutboundEmail(BaseModel):
    """Message-IDs we sent, so client replies thread back onto the right ticket."""

    ticket = models.ForeignKey(SupportTicket, on_delete=models.CASCADE, related_name="outbound_emails")
    comment = models.ForeignKey("db.IssueComment", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    message_id = models.CharField(max_length=998, db_index=True)
    to_address = models.EmailField()

    class Meta:
        db_table = "support_outbound_emails"


class CannedResponse(BaseModel):
    """Reusable reply templates."""

    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="support_canned_responses")
    # Null = available in every desk of the workspace.
    desk = models.ForeignKey(SupportDesk, on_delete=models.CASCADE, null=True, blank=True, related_name="canned_responses")
    title = models.CharField(max_length=255)
    shortcut = models.CharField(max_length=64, blank=True, default="")
    body_html = models.TextField()

    class Meta:
        db_table = "support_canned_responses"
        ordering = ("title",)


# ---------------------------------------------------------------- SLA, escalation and Phase 7


class EscalationLevel(models.TextChoices):
    L1 = "l1", "L1"
    L2 = "l2", "L2"
    L3 = "l3", "L3"
    ENGINEERING = "engineering", "Engineering"


ESCALATION_ORDER = ("l1", "l2", "l3", "engineering")

# Plane priority -> the P-level used in SLA targets.
SLA_PRIORITIES = ("urgent", "high", "medium", "low")


class SLACalendar(BaseModel):
    """When the SLA clock runs: round the clock, or business hours in a time zone, minus holidays."""

    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="support_sla_calendars")
    name = models.CharField(max_length=255)
    time_zone = models.CharField(max_length=64, default="UTC")
    is_24x7 = models.BooleanField(default=False)
    # 0 = Monday ... 6 = Sunday
    business_days = ArrayField(models.IntegerField(), default=list, blank=True)
    start_time = models.TimeField(default="09:00")
    end_time = models.TimeField(default="17:00")

    class Meta:
        db_table = "support_sla_calendars"
        ordering = ("name",)


class SLAHoliday(BaseModel):
    calendar = models.ForeignKey(SLACalendar, on_delete=models.CASCADE, related_name="holidays")
    date = models.DateField()
    name = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "support_sla_holidays"
        ordering = ("date",)


class SLAPolicy(BaseModel):
    """Targets for a desk (or every desk when `desk` is empty), by priority and customer tier."""

    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="support_sla_policies")
    desk = models.ForeignKey(SupportDesk, on_delete=models.CASCADE, null=True, blank=True, related_name="sla_policies")
    name = models.CharField(max_length=255)
    calendar = models.ForeignKey(SLACalendar, on_delete=models.PROTECT, related_name="policies")
    is_active = models.BooleanField(default=True)
    # The clock also pauses in these states (the desk's "waiting" state always pauses it).
    pause_state_ids = ArrayField(models.UUIDField(), default=list, blank=True)
    # Warn when this share of a target is used up.
    warn_at_percent = models.PositiveSmallIntegerField(default=80)

    class Meta:
        db_table = "support_sla_policies"
        ordering = ("name",)


class SLATarget(BaseModel):
    policy = models.ForeignKey(SLAPolicy, on_delete=models.CASCADE, related_name="targets")
    priority = models.CharField(max_length=30)
    # Empty = every tier without a more specific row.
    tier = models.CharField(max_length=32, blank=True, default="")
    first_response_minutes = models.PositiveIntegerField()
    resolution_minutes = models.PositiveIntegerField()

    class Meta:
        db_table = "support_sla_targets"
        constraints = [
            models.UniqueConstraint(
                fields=["policy", "priority", "tier"],
                condition=models.Q(deleted_at__isnull=True),
                name="support_sla_target_unique",
            )
        ]


class TicketSLA(BaseModel):
    """Computed SLA state of a ticket, refreshed from the work item's state history."""

    ticket = models.OneToOneField(SupportTicket, on_delete=models.CASCADE, related_name="sla")
    policy = models.ForeignKey(SLAPolicy, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    first_response_target = models.PositiveIntegerField(null=True, blank=True)
    resolution_target = models.PositiveIntegerField(null=True, blank=True)
    first_response_due_at = models.DateTimeField(null=True, blank=True, db_index=True)
    resolution_due_at = models.DateTimeField(null=True, blank=True, db_index=True)
    first_response_warn_at = models.DateTimeField(null=True, blank=True)
    resolution_warn_at = models.DateTimeField(null=True, blank=True)
    first_response_breached_at = models.DateTimeField(null=True, blank=True)
    resolution_breached_at = models.DateTimeField(null=True, blank=True)
    first_response_warned_at = models.DateTimeField(null=True, blank=True)
    resolution_warned_at = models.DateTimeField(null=True, blank=True)
    first_response_alerted_at = models.DateTimeField(null=True, blank=True)
    resolution_alerted_at = models.DateTimeField(null=True, blank=True)
    first_response_minutes_used = models.IntegerField(null=True, blank=True)
    resolution_minutes_used = models.IntegerField(null=True, blank=True)
    is_paused = models.BooleanField(default=False)
    resolved_at = models.DateTimeField(null=True, blank=True)
    reopen_count = models.PositiveIntegerField(default=0)
    computed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "support_ticket_sla"


class TicketEscalation(BaseModel):
    """History of escalations; each row is one move between levels."""

    ticket = models.ForeignKey(SupportTicket, on_delete=models.CASCADE, related_name="escalations")
    from_level = models.CharField(max_length=16, choices=EscalationLevel.choices)
    to_level = models.CharField(max_length=16, choices=EscalationLevel.choices)
    reason = models.TextField(blank=True, default="")
    escalated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    dev_issue = models.ForeignKey("db.Issue", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        db_table = "support_ticket_escalations"
        ordering = ("created_at",)


class AgentStatus(models.TextChoices):
    AVAILABLE = "available", "Available"
    BUSY = "busy", "Busy"
    OFFLINE = "offline", "Offline"


class AgentAvailability(BaseModel):
    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="support_agents")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="support_availability")
    status = models.CharField(max_length=16, choices=AgentStatus.choices, default=AgentStatus.AVAILABLE)
    skills = ArrayField(models.CharField(max_length=64), default=list, blank=True)
    max_open_tickets = models.PositiveIntegerField(default=15)

    class Meta:
        db_table = "support_agent_availability"
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "user"],
                condition=models.Q(deleted_at__isnull=True),
                name="support_agent_unique_per_workspace",
            )
        ]


class HandoverNote(BaseModel):
    desk = models.ForeignKey(SupportDesk, on_delete=models.CASCADE, related_name="handover_notes")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    body = models.TextField()

    class Meta:
        db_table = "support_handover_notes"
        ordering = ("-created_at",)


class MajorIncident(BaseModel):
    """A parent incident. Linked tickets receive its public updates."""

    desk = models.ForeignKey(SupportDesk, on_delete=models.CASCADE, related_name="incidents")
    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="support_incidents")
    title = models.CharField(max_length=255)
    issue = models.ForeignKey("db.Issue", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    is_resolved = models.BooleanField(default=False)
    resolved_at = models.DateTimeField(null=True, blank=True)
    tickets = models.ManyToManyField(SupportTicket, related_name="incidents", blank=True)

    class Meta:
        db_table = "support_major_incidents"
        ordering = ("-created_at",)


class MergeRecord(BaseModel):
    """What a merge moved, so that it can be undone. One live record per merged ticket."""

    source = models.ForeignKey(SupportTicket, on_delete=models.CASCADE, related_name="merge_records")
    target = models.ForeignKey(SupportTicket, on_delete=models.CASCADE, related_name="+")
    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="+")
    # JSON: comment/attachment ids moved, watcher/contact ids added, repointed tickets, relation, old state and fields.
    data = models.JSONField(default=dict)

    class Meta:
        db_table = "support_merge_records"


class IncidentUpdate(BaseModel):
    incident = models.ForeignKey(MajorIncident, on_delete=models.CASCADE, related_name="updates")
    body = models.TextField()
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    ticket_count = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "support_incident_updates"
        ordering = ("-created_at",)


class CSATSurvey(BaseModel):
    ticket = models.ForeignKey(SupportTicket, on_delete=models.CASCADE, related_name="surveys")
    token = models.CharField(max_length=128, unique=True, default=new_invite_token)
    rating = models.PositiveSmallIntegerField(null=True, blank=True)
    comment = models.TextField(blank=True, default="")
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "support_csat_surveys"
        ordering = ("-created_at",)


class AutoAssignSetting(BaseModel):
    desk = models.OneToOneField(SupportDesk, on_delete=models.CASCADE, related_name="auto_assign")
    is_enabled = models.BooleanField(default=False)

    class Meta:
        db_table = "support_auto_assign"


class JiraHistoryEntry(BaseModel):
    """Marks a history row (IssueActivity) as copied from Jira, so a re-run skips it and --undo removes it."""

    activity = models.OneToOneField("db.IssueActivity", on_delete=models.CASCADE, related_name="jira_history")
    external_id = models.CharField(max_length=255, db_index=True)  # "<jira history id>:<item index>"

    class Meta:
        db_table = "support_jira_history_entries"


# ---------------------------------------------------------------- regions and on-call


class Region(BaseModel):
    """A follow-the-sun support region (APAC, EMEA, LATAM). Its shift window is in the region's time zone."""

    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="support_regions")
    code = models.CharField(max_length=16)
    name = models.CharField(max_length=64)
    time_zone = models.CharField(max_length=64, default="UTC")
    shift_start = models.TimeField(default=time(8, 0))
    shift_end = models.TimeField(default=time(20, 0))

    class Meta:
        db_table = "support_regions"
        ordering = ("code",)
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "code"],
                condition=models.Q(deleted_at__isnull=True),
                name="support_region_unique_code",
            )
        ]

    def __str__(self):
        return self.code


class RegionMembership(BaseModel):
    """Who belongs to a region and when. Moving someone closes the old row, so history is kept."""

    region = models.ForeignKey(Region, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="support_regions")
    level = models.CharField(max_length=2, default="l1")  # l1, l2, l3 (l3 = region team lead)
    starts_on = models.DateField(default=timezone.localdate)
    ends_on = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "support_region_memberships"
        ordering = ("-starts_on",)


class OnCallShift(BaseModel):
    """Explicit on-call slot for a region. The on-call person is preferred by auto-assignment."""

    region = models.ForeignKey(Region, on_delete=models.CASCADE, related_name="shifts")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="support_oncall")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    note = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "support_oncall_shifts"
        ordering = ("starts_at",)


# ---------------------------------------------------------------- customer boards


class CustomerBoard(BaseModel):
    """A customer organisation can have several boards (projects)."""

    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="boards")
    project = models.ForeignKey("db.Project", on_delete=models.CASCADE, related_name="support_customer_boards")

    class Meta:
        db_table = "support_customer_boards"
        constraints = [
            models.UniqueConstraint(
                fields=["customer", "project"],
                condition=models.Q(deleted_at__isnull=True),
                name="support_customer_board_unique",
            )
        ]


# ---------------------------------------------------------------- knowledge base


class KBCategory(BaseModel):
    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="kb_categories")
    # Null desk = shared by every desk.
    desk = models.ForeignKey(SupportDesk, on_delete=models.CASCADE, null=True, blank=True, related_name="kb_categories")
    name = models.CharField(max_length=128)
    sort_order = models.IntegerField(default=0)

    class Meta:
        db_table = "support_kb_categories"
        ordering = ("sort_order", "name")


class KBArticle(BaseModel):
    DRAFT, PUBLISHED = "draft", "published"
    workspace = models.ForeignKey("db.Workspace", on_delete=models.CASCADE, related_name="kb_articles")
    desk = models.ForeignKey(SupportDesk, on_delete=models.CASCADE, null=True, blank=True, related_name="kb_articles")
    category = models.ForeignKey(KBCategory, on_delete=models.SET_NULL, null=True, blank=True, related_name="articles")
    title = models.CharField(max_length=255)
    body_html = models.TextField(blank=True, default="")
    status = models.CharField(max_length=16, default=DRAFT, choices=[(DRAFT, "Draft"), (PUBLISHED, "Published")])
    # Internal articles are for agents only; they never reach the customer portal.
    is_internal = models.BooleanField(default=False)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    published_at = models.DateTimeField(null=True, blank=True)
    view_count = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "support_kb_articles"
        ordering = ("title",)
