# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Hook into Plane's activity pipeline without touching core files.

Plane writes activities with bulk_create (no post_save), inside the issue_activity Celery task. When that task
finishes we look up the activities it wrote (same issue, same epoch) and hand them to our own task.
"""

from celery.signals import task_postrun

ISSUE_ACTIVITY_TASK = "plane.bgtasks.issue_activities_task.issue_activity"


@task_postrun.connect(dispatch_uid="slackbridge_issue_activity_postrun")
def on_issue_activity_done(sender=None, task_id=None, task=None, args=None, kwargs=None, **extra):
    name = getattr(sender, "name", None) or getattr(task, "name", None)
    if name != ISSUE_ACTIVITY_TASK:
        return
    kwargs = kwargs or {}
    issue_id, epoch = kwargs.get("issue_id"), kwargs.get("epoch")
    if not issue_id or epoch is None:
        return
    try:
        from plane.slackbridge.tasks import dispatch_issue_events

        dispatch_issue_events.delay(str(issue_id), epoch)
    except Exception:  # Slack must never break issue writes
        import logging

        logging.getLogger(__name__).exception("slackbridge: could not queue issue events")
