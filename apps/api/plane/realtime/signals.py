# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Turn model changes into project events (see publisher.py). Signal handlers never raise."""

import logging

from celery.signals import task_postrun
from django.db.models.signals import post_delete, post_save

from plane.db.models import (
    CycleIssue,
    FileAsset,
    Issue,
    IssueAssignee,
    IssueComment,
    IssueLabel,
    IssueRelation,
    ModuleIssue,
)
from plane.realtime.publisher import enqueue, publish_now
from plane.timetracking.models import WorkLog
from plane.workitems.models import CustomFieldValue, IssueComponent, IssueExtra, IssueRelease

logger = logging.getLogger(__name__)

ISSUE_ACTIVITY_TASK = "plane.bgtasks.issue_activities_task.issue_activity"

UPDATED, CREATED, DELETED = "issue.updated", "issue.created", "issue.deleted"


def _actor(instance):
    return getattr(instance, "updated_by_id", None) or getattr(instance, "created_by_id", None)


def _issue_ids(sender, instance):
    if sender is Issue:
        return [instance.id]
    if sender is IssueRelation:
        return [instance.issue_id, instance.related_issue_id]
    return [getattr(instance, "issue_id", None)]


def _event_type(sender, instance, created, deleted):
    if sender is Issue:
        if deleted or instance.deleted_at:
            return DELETED
        return CREATED if created else UPDATED
    if sender is IssueComment:
        return "comment"
    if sender is WorkLog:
        return "worklog"
    if sender in (CycleIssue, ModuleIssue):
        return "sprint"
    return UPDATED


def _handle(sender, instance, created=False, deleted=False):
    try:
        if sender is FileAsset and instance.entity_type != FileAsset.EntityTypeContext.ISSUE_ATTACHMENT:
            return
        event_type = _event_type(sender, instance, created, deleted)
        project_id = getattr(instance, "project_id", None)
        for issue_id in _issue_ids(sender, instance):
            enqueue(event_type, project_id, issue_id, _actor(instance))
    except Exception:
        logger.warning("realtime: signal handler failed for %s", sender.__name__, exc_info=True)


def _on_save(sender, instance, created=False, raw=False, **kwargs):
    if raw:
        return
    _handle(sender, instance, created=created)


def _on_delete(sender, instance, **kwargs):
    _handle(sender, instance, deleted=True)


WATCHED = (
    Issue,
    IssueAssignee,
    IssueLabel,
    CycleIssue,
    ModuleIssue,
    IssueComment,
    IssueRelation,
    FileAsset,
    WorkLog,
    IssueRelease,
    IssueComponent,
    CustomFieldValue,
    IssueExtra,
)

for _model in WATCHED:
    post_save.connect(_on_save, sender=_model, weak=False, dispatch_uid=f"realtime_save_{_model.__name__}")
    post_delete.connect(_on_delete, sender=_model, weak=False, dispatch_uid=f"realtime_delete_{_model.__name__}")


def _type_from_activity(activity_type):
    activity_type = activity_type or ""
    if activity_type.startswith("comment."):
        return "comment"
    if activity_type == "issue.activity.created":
        return CREATED
    if activity_type == "issue.activity.deleted":
        return DELETED
    return UPDATED


@task_postrun.connect(dispatch_uid="realtime_issue_activity_postrun")
def on_issue_activity_done(sender=None, task=None, args=None, kwargs=None, **extra):
    """bulk_update and queryset.update do not signal, but every API write queues this task."""
    name = getattr(sender, "name", None) or getattr(task, "name", None)
    if name != ISSUE_ACTIVITY_TASK:
        return
    try:
        kwargs = kwargs or {}
        publish_now(
            _type_from_activity(kwargs.get("type")),
            kwargs.get("project_id"),
            kwargs.get("issue_id"),
            kwargs.get("actor_id"),
        )
    except Exception:
        logger.warning("realtime: issue_activity postrun failed", exc_info=True)
