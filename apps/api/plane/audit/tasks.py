# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from celery import shared_task

from .services import purge_expired


@shared_task
def purge_audit_log():
    return purge_expired()
