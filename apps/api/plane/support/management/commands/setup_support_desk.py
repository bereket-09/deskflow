# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Turn an existing project into a support desk: waiting/reopen states and SLA defaults. Idempotent.

python manage.py setup_support_desk --workspace ops --project SUP
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from plane.db.models import Project, State, Workspace
from plane.support.models import SLAPolicy, SupportDesk
from plane.support.views.sla import create_default_policy


class Command(BaseCommand):
    help = "Create the support desk configuration for a project (waiting state, reopen state, SLA defaults)."

    def add_arguments(self, parser):
        parser.add_argument("--workspace", required=True)
        parser.add_argument("--project", required=True, help="Project identifier, e.g. SUP")
        parser.add_argument("--waiting", default="Waiting on customer")
        parser.add_argument("--reopen", default="In Progress")
        parser.add_argument("--name", default="")

    @transaction.atomic
    def handle(self, *args, **opts):
        ws = Workspace.objects.filter(slug=opts["workspace"]).first()
        project = Project.objects.filter(workspace=ws, identifier=opts["project"]).first() if ws else None
        if project is None:
            raise CommandError("Workspace or project not found")

        def state(name):
            row = State.objects.filter(project=project, name__iexact=name).first()
            if row is None:
                raise CommandError(f"State '{name}' not found in {project.identifier}")
            return row

        desk, created = SupportDesk.objects.get_or_create(
            project=project,
            defaults={"workspace": ws, "display_name": opts["name"] or project.name},
        )
        desk.waiting_state = state(opts["waiting"])
        desk.reopen_state = state(opts["reopen"])
        desk.is_enabled = True
        desk.save()
        policy_new = False
        if not SLAPolicy.objects.filter(workspace=ws).exists():
            create_default_policy(ws)
            policy_new = True
        self.stdout.write(
            f"Desk {'created' if created else 'updated'} for {project.identifier}; "
            f"SLA defaults {'created' if policy_new else 'already present'}"
        )
