# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.apps import AppConfig


class SupportConfig(AppConfig):
    name = "plane.support"
    label = "support"
    verbose_name = "Support desk"

    def ready(self):
        from . import signals  # noqa: F401
