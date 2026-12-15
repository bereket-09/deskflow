# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""When Plane's issue_activity task finishes, hand its activities to the rule engine (same hook as slackbridge)."""

import logging

from celery.signals import task_postrun

ISSUE_ACTIVITY_TASK = "plane.bgtasks.issue_activities_task.issue_activity"


@task_postrun.connect(dispatch_uid="automation_issue_activity_postrun")
def on_issue_activity_done(sender=None, task_id=None, task=None, args=None, kwargs=None, **extra):
    name = getattr(sender, "name", None) or getattr(task, "name", None)
    if name != ISSUE_ACTIVITY_TASK:
        return
    kwargs = kwargs or {}
    issue_id, epoch = kwargs.get("issue_id"), kwargs.get("epoch")
    if not issue_id or epoch is None:
        return
    try:
        from plane.automation.tasks import process_issue_activities

        process_issue_activities.delay(str(issue_id), epoch)
    except Exception:  # rules must never break issue writes
        logging.getLogger(__name__).exception("automation: could not queue rule run")
