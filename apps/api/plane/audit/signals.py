# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.dispatch import receiver

from .services import record


@receiver(user_logged_in)
def _on_login(sender, request, user, **kwargs):
    if request is not None:
        record(request, "auth.sign_in", user=user, target_type="user", target_id=user.pk)


@receiver(user_logged_out)
def _on_logout(sender, request, user, **kwargs):
    if request is not None and user is not None:
        record(request, "auth.sign_out", user=user, target_type="user", target_id=user.pk)
