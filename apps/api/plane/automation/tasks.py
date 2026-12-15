# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from celery import shared_task

from plane.automation import engine


@shared_task
def process_issue_activities(issue_id, epoch):
    return engine.process_activities(issue_id, epoch)


@shared_task
def run_scheduled_rules():
    return engine.run_scheduled()


@shared_task
def prune_runs(days=30):
    from datetime import timedelta

    from django.utils import timezone

    from plane.automation.models import AutomationRun

    return AutomationRun.objects.filter(created_at__lt=timezone.now() - timedelta(days=days)).delete()[0]
