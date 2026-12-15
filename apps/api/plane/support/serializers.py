# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from rest_framework import serializers

from plane.license.utils.encryption import encrypt_data
from plane.support.models import (
    PRIORITY_LABELS,
    CannedResponse,
    Customer,
    CustomerContact,
    InboundEmail,
    SupportDesk,
    SupportTicket,
)
from plane.support.services.tickets import sanitize_html

# ---------------------------------------------------------------- team side


class CustomerSerializer(serializers.ModelSerializer):
    open_tickets = serializers.IntegerField(read_only=True, required=False)
    contact_count = serializers.IntegerField(read_only=True, required=False)

    class Meta:
        model = Customer
        fields = [
            "id",
            "name",
            "email_domains",
            "sla_tier",
            "region",
            "contract_reference",
            "notes",
            "external_id",
            "is_active",
            "open_tickets",
            "contact_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_region(self, value):
        workspace_id = self.context.get("workspace_id")
        if value is not None and workspace_id and str(value.workspace_id) != str(workspace_id):
            raise serializers.ValidationError("Pick a region of this workspace")
        return value

    def validate_email_domains(self, value):
        cleaned = sorted({d.strip().lower().lstrip("@") for d in value if d and d.strip()})
        for domain in cleaned:
            if "." not in domain or " " in domain:
                raise serializers.ValidationError(f"'{domain}' is not a valid domain")
        return cleaned


class CustomerContactSerializer(serializers.ModelSerializer):
    customer_name = serializers.CharField(source="customer.name", read_only=True, default=None)
    has_portal_access = serializers.SerializerMethodField()
    pending_invite = serializers.SerializerMethodField()

    class Meta:
        model = CustomerContact
        fields = [
            "id",
            "customer",
            "customer_name",
            "email",
            "name",
            "phone",
            "can_view_organisation_tickets",
            "is_active",
            "has_portal_access",
            "pending_invite",
            "last_seen_at",
            "created_at",
        ]
        read_only_fields = ["id", "last_seen_at", "created_at"]

    def get_has_portal_access(self, obj):
        return obj.user_id is not None

    def get_pending_invite(self, obj):
        invite = next((i for i in obj.invites.all() if i.is_usable), None)
        return invite.expires_at if invite else None

    def validate_customer(self, value):
        workspace_id = self.context.get("workspace_id")
        if value is not None and str(value.workspace_id) != str(workspace_id):
            raise serializers.ValidationError("Customer not found")
        return value


class SupportDeskSerializer(serializers.ModelSerializer):
    imap_password = serializers.CharField(write_only=True, required=False, allow_blank=True)
    has_imap_password = serializers.SerializerMethodField()
    project_name = serializers.CharField(source="project.name", read_only=True)
    project_identifier = serializers.CharField(source="project.identifier", read_only=True)

    class Meta:
        model = SupportDesk
        fields = [
            "id",
            "project",
            "project_name",
            "project_identifier",
            "is_enabled",
            "portal_enabled",
            "display_name",
            "waiting_state",
            "reopen_state",
            "default_priority",
            "email_address",
            "imap_host",
            "imap_port",
            "imap_username",
            "imap_password",
            "has_imap_password",
            "imap_folder",
            "imap_use_ssl",
            "inbound_webhook_secret",
            "accept_unknown_senders",
        ]
        read_only_fields = ["id", "inbound_webhook_secret"]

    def get_has_imap_password(self, obj):
        return bool(obj.imap_password_encrypted)

    def validate(self, attrs):
        project = attrs.get("project") or getattr(self.instance, "project", None)
        for field in ("waiting_state", "reopen_state"):
            state = attrs.get(field)
            if state is not None and project is not None and state.project_id != project.id:
                raise serializers.ValidationError({field: "State must belong to the desk's project"})
        if "default_priority" in attrs and attrs["default_priority"] not in PRIORITY_LABELS:
            raise serializers.ValidationError({"default_priority": "Invalid priority"})
        return attrs

    def _apply_password(self, validated_data):
        password = validated_data.pop("imap_password", None)
        if password is not None:
            validated_data["imap_password_encrypted"] = encrypt_data(password) if password else ""
        return validated_data

    def create(self, validated_data):
        return super().create(self._apply_password(validated_data))

    def update(self, instance, validated_data):
        validated_data.pop("project", None)  # a desk never moves to another project
        return super().update(instance, self._apply_password(validated_data))


class SupportTicketSerializer(serializers.ModelSerializer):
    key = serializers.SerializerMethodField()
    name = serializers.CharField(source="issue.name", read_only=True)
    priority = serializers.CharField(source="issue.priority", read_only=True)
    priority_label = serializers.SerializerMethodField()
    state = serializers.UUIDField(source="issue.state_id", read_only=True)
    state_name = serializers.CharField(source="issue.state.name", read_only=True, default=None)
    state_group = serializers.CharField(source="issue.state.group", read_only=True, default=None)
    project = serializers.UUIDField(source="issue.project_id", read_only=True)
    assignee_ids = serializers.SerializerMethodField()
    customer_name = serializers.CharField(source="customer.name", read_only=True, default=None)
    customer_sla_tier = serializers.CharField(source="customer.sla_tier", read_only=True, default=None)
    reporter_email = serializers.CharField(source="reporter.email", read_only=True, default=None)
    reporter_name = serializers.CharField(source="reporter.name", read_only=True, default=None)
    sla = serializers.SerializerMethodField()
    merged_into_key = serializers.SerializerMethodField()

    class Meta:
        model = SupportTicket
        fields = [
            "id",
            "issue",
            "key",
            "name",
            "priority",
            "priority_label",
            "state",
            "state_name",
            "state_group",
            "project",
            "assignee_ids",
            "desk",
            "customer",
            "customer_name",
            "customer_sla_tier",
            "reporter",
            "reporter_email",
            "reporter_name",
            "channel",
            "first_response_at",
            "last_customer_activity_at",
            "last_agent_activity_at",
            "merged_into",
            "merged_into_key",
            "escalation_level",
            "sla",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_sla(self, obj):
        from plane.support.services.sla import sla_payload

        return sla_payload(obj)

    def get_key(self, obj):
        return f"{obj.issue.project.identifier}-{obj.issue.sequence_id}"

    def get_merged_into_key(self, obj):
        target = obj.merged_into
        return f"{target.issue.project.identifier}-{target.issue.sequence_id}" if target else None

    def get_priority_label(self, obj):
        return PRIORITY_LABELS.get(obj.issue.priority, obj.issue.priority)

    def get_assignee_ids(self, obj):
        return [str(user.id) for user in obj.issue.assignees.all()]


class CannedResponseSerializer(serializers.ModelSerializer):
    class Meta:
        model = CannedResponse
        fields = ["id", "desk", "title", "shortcut", "body_html", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_body_html(self, value):
        return sanitize_html(value)

    def validate_desk(self, value):
        workspace_id = self.context.get("workspace_id")
        if value is not None and str(value.workspace_id) != str(workspace_id):
            raise serializers.ValidationError("Desk not found")
        return value


class InboundEmailSerializer(serializers.ModelSerializer):
    class Meta:
        model = InboundEmail
        fields = ["id", "message_id", "from_address", "subject", "status", "ticket", "error", "created_at"]
        read_only_fields = fields


# ---------------------------------------------------------------- client side (portal)
# Deliberately small: nothing about assignees, internal states, other customers or internal notes.


class PortalTicketSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    key = serializers.SerializerMethodField()
    title = serializers.CharField(source="issue.name")
    status = serializers.SerializerMethodField()
    priority = serializers.SerializerMethodField()
    reporter_name = serializers.SerializerMethodField()
    is_mine = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField()
    updated_at = serializers.DateTimeField(source="issue.updated_at")

    def get_key(self, obj):
        return f"{obj.issue.project.identifier}-{obj.issue.sequence_id}"

    def get_status(self, obj):
        """Clients see simple statuses, not the team's internal workflow."""
        desk = obj.desk
        state = obj.issue.state
        if state is None:
            return "Open"
        if desk.waiting_state_id and state.id == desk.waiting_state_id:
            return "Waiting on you"
        return {
            "backlog": "Open",
            "unstarted": "Open",
            "triage": "Open",
            "started": "In progress",
            "completed": "Resolved",
            "cancelled": "Closed",
        }.get(state.group, "Open")

    def get_priority(self, obj):
        return PRIORITY_LABELS.get(obj.issue.priority, "Unset")

    def get_reporter_name(self, obj):
        return (obj.reporter.name or obj.reporter.email) if obj.reporter else None

    def get_is_mine(self, obj):
        contact = self.context.get("contact")
        return bool(contact and obj.reporter_id == contact.id)


class PortalTicketDetailSerializer(PortalTicketSerializer):
    description_html = serializers.CharField(source="issue.description_html")


class PortalCommentSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    body_html = serializers.CharField(source="comment_html")
    parent = serializers.UUIDField(source="parent_id", allow_null=True, default=None)
    author_name = serializers.SerializerMethodField()
    from_team = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField()

    def get_from_team(self, obj):
        return obj.external_source != "support_customer"

    def get_author_name(self, obj):
        if obj.external_source == "support_customer":
            contact = self.context.get("contacts_by_id", {}).get(obj.external_id)
            if contact:
                return contact.name or contact.email
        if obj.actor:
            return obj.actor.display_name or obj.actor.first_name or "Support"
        return "Support"


class PortalTicketCreateSerializer(serializers.Serializer):
    desk = serializers.UUIDField()
    title = serializers.CharField(max_length=255)
    description_html = serializers.CharField(required=False, allow_blank=True, default="")
    priority = serializers.ChoiceField(choices=["urgent", "high", "medium", "low"], required=False)


class PortalCommentCreateSerializer(serializers.Serializer):
    body_html = serializers.CharField()
    parent = serializers.UUIDField(required=False, allow_null=True, default=None)
