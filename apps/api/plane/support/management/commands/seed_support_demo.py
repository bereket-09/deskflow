# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
Local demo data for the support desk. Development only.

    ALLOW_DEMO_SEED=1 python manage.py seed_support_demo

Writes the generated sign-in details to /code/.env.demo (gitignored) instead of printing them.
"""

import os
import secrets

from django.core.management.base import BaseCommand, CommandError
from django.conf import settings

from plane.db.models import (
    IssueComment,
    Profile,
    Project,
    ProjectMember,
    State,
    User,
    Workspace,
    WorkspaceMember,
)
from plane.license.models import Instance, InstanceAdmin
from plane.support.models import CannedResponse, Customer, CustomerContact, SupportDesk, TicketChannel
from plane.support.services.tickets import add_customer_reply, create_ticket

ADMIN_EMAIL = "admin@plane.test"
CLIENT_EMAIL = "noc@acme-telecom.test"


def _user(email, first, last):
    user = User.objects.filter(email=email).first()
    password = secrets.token_urlsafe(12)
    if user is None:
        user = User.objects.create(email=email, username=email.split("@")[0], first_name=first, last_name=last)
    user.set_password(password)
    user.is_active = True
    user.is_password_autoset = False
    user.save()
    profile, _ = Profile.objects.get_or_create(user=user)
    profile.is_onboarded = True
    profile.save()
    return user, password


def _states(project, ws):
    spec = [
        ("Backlog", "backlog", "#a3a3a3", False),
        ("Open", "unstarted", "#3f76ff", True),
        ("In progress", "started", "#f59e0b", False),
        ("Waiting on customer", "started", "#a855f7", False),
        ("Resolved", "completed", "#16a34a", False),
        ("Closed", "cancelled", "#6b7280", False),
    ]
    states = {}
    for i, (name, group, color, default) in enumerate(spec):
        states[name], _ = State.objects.get_or_create(
            project=project,
            name=name,
            defaults={"group": group, "color": color, "default": default, "workspace": ws, "sequence": (i + 1) * 15000},
        )
    return states


class Command(BaseCommand):
    help = "Create local demo data for the support desk (development only)"

    def handle(self, *args, **options):
        if not (settings.DEBUG or os.environ.get("ALLOW_DEMO_SEED") == "1"):
            raise CommandError("Development only: set ALLOW_DEMO_SEED=1 to run.")

        admin, admin_pw = _user(ADMIN_EMAIL, "Dev", "Admin")
        instance = Instance.objects.last()
        if instance:
            InstanceAdmin.objects.get_or_create(user=admin, instance=instance, defaults={"role": 20})
            instance.is_setup_done = True
            instance.is_signup_screen_visited = True
            instance.save()

        ws, _ = Workspace.objects.get_or_create(slug="ops", defaults={"name": "Ops", "owner": admin})
        WorkspaceMember.objects.get_or_create(workspace=ws, member=admin, defaults={"role": 20})
        profile = Profile.objects.get(user=admin)
        profile.last_workspace_id = ws.id
        profile.save()

        support, _ = Project.objects.get_or_create(
            workspace=ws, identifier="SUP", defaults={"name": "Customer Support", "network": 2}
        )
        platform, _ = Project.objects.get_or_create(
            workspace=ws, identifier="PLAT", defaults={"name": "Platform Engineering", "network": 2}
        )
        for project in (support, platform):
            ProjectMember.objects.get_or_create(project=project, member=admin, defaults={"role": 20, "workspace": ws})
        states = _states(support, ws)
        _states(platform, ws)

        desk, _ = SupportDesk.objects.get_or_create(
            project=support,
            defaults={
                "workspace": ws,
                "display_name": "Ops Support",
                "waiting_state": states["Waiting on customer"],
                "reopen_state": states["Open"],
                "email_address": "support@plane.test",
            },
        )

        acme, _ = Customer.objects.get_or_create(
            workspace=ws,
            name="Acme Telecom",
            defaults={
                "email_domains": ["acme-telecom.test"],
                "sla_tier": "enterprise",
                "contract_reference": "MSA-2026-014",
            },
        )
        globex, _ = Customer.objects.get_or_create(
            workspace=ws, name="Globex Mobile", defaults={"email_domains": ["globex.test"], "sla_tier": "standard"}
        )

        client_user, client_pw = _user(CLIENT_EMAIL, "Acme", "NOC")
        noc, _ = CustomerContact.objects.get_or_create(
            workspace=ws, email=CLIENT_EMAIL, defaults={"customer": acme, "name": "Acme NOC", "user": client_user}
        )
        noc.user = client_user
        noc.save()
        lina, _ = CustomerContact.objects.get_or_create(
            workspace=ws, email="lina@acme-telecom.test", defaults={"customer": acme, "name": "Lina Haile"}
        )
        sam, _ = CustomerContact.objects.get_or_create(
            workspace=ws, email="sam@globex.test", defaults={"customer": globex, "name": "Sam Ortiz"}
        )

        if not desk.tickets.exists():
            t1 = create_ticket(
                desk=desk,
                name="SMS MT delivery failing to roaming subscribers",
                description_html="<p>Since 09:40 UTC MT SMS to subscribers roaming in KE are not delivered. "
                "Error from SMSC: <code>absentSubscriberSM</code>.</p>",
                contact=noc,
                channel=TicketChannel.PORTAL,
                actor=client_user,
                priority="urgent",
            )
            IssueComment.objects.create(
                issue=t1.issue,
                project=support,
                workspace=ws,
                actor=admin,
                access="INTERNAL",
                comment_html="<p>Internal: looks like the HLR in KE is answering with stale VLR. Escalating to Platform.</p>",
            )
            IssueComment.objects.create(
                issue=t1.issue,
                project=support,
                workspace=ws,
                actor=admin,
                access="EXTERNAL",
                comment_html="<p>Thanks, we can reproduce it and are working with the roaming partner. Next update within 1 hour.</p>",
            )
            add_customer_reply(
                ticket=t1,
                contact=noc,
                body_html="<p>Thanks. Affected MSISDN sample attached in the portal.</p>",
                actor=client_user,
            )

            t2 = create_ticket(
                desk=desk,
                name="Monthly CDR export missing 2 days",
                description_html="<p>The November CDR export is missing the 14th and 15th.</p>",
                contact=lina,
                channel=TicketChannel.EMAIL,
                priority="medium",
            )
            t2.issue.state = states["Waiting on customer"]
            t2.issue.save()
            create_ticket(
                desk=desk,
                name="Request: add new sender ID 'GLOBEXPAY'",
                description_html="<p>Please whitelist sender ID GLOBEXPAY for A2P traffic.</p>",
                contact=sam,
                channel=TicketChannel.PHONE,
                actor=admin,
                priority="low",
            )
            create_ticket(
                desk=desk,
                name="Diameter Gy timeouts during peak",
                description_html="<p>CCR-U timeouts between 19:00 and 21:00 local.</p>",
                contact=sam,
                channel=TicketChannel.EMAIL,
                priority="high",
            )

        CannedResponse.objects.get_or_create(
            workspace=ws,
            title="Acknowledge P1",
            defaults={
                "shortcut": "/p1",
                "body_html": "<p>We have received your P1 report and an engineer is on it. Next update within 30 minutes.</p>",
            },
        )
        CannedResponse.objects.get_or_create(
            workspace=ws,
            title="Need more information",
            defaults={
                "shortcut": "/info",
                "body_html": "<p>Could you share the affected numbers, timestamps (UTC) and any error codes?</p>",
            },
        )

        with open("/code/.env.demo", "w") as fh:
            fh.write(
                "# Local demo sign-ins created by `manage.py seed_support_demo`. Development only.\n"
                f"DEMO_ADMIN_EMAIL={ADMIN_EMAIL}\nDEMO_ADMIN_PASSWORD={admin_pw}\n"
                f"DEMO_CLIENT_EMAIL={CLIENT_EMAIL}\nDEMO_CLIENT_PASSWORD={client_pw}\n"
            )
        self.stdout.write(self.style.SUCCESS("Support demo data ready. Sign-in details written to apps/api/.env.demo"))
