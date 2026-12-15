# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""New work items get Jira's default type: Task, or Sub-task under a story / task / bug."""

from django.db.models.signals import post_save
from django.dispatch import receiver

from plane.db.models import Issue


@receiver(post_save, sender=Issue, dispatch_uid="workitems_default_type")
def set_default_type(sender, instance, created, raw=False, **kwargs):
    if raw or not created or instance.type_id:
        return
    from plane.workitems.types import default_type_for

    parent_type = None
    if instance.parent_id:
        parent_type = Issue.all_objects.filter(pk=instance.parent_id).values_list("type", flat=True).first()
        if parent_type:
            from plane.db.models import IssueType

            parent_type = IssueType.objects.filter(pk=parent_type).first()
    issue_type = default_type_for(instance.project, parent_type)
    if issue_type:
        Issue.all_objects.filter(pk=instance.pk).update(type=issue_type)
        instance.type = issue_type
