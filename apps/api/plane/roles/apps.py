# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from django.apps import AppConfig


class RolesConfig(AppConfig):
    name = "plane.roles"
    label = "roles"

    def ready(self):
        # Warm the "does any role restrict fields" memo so the first request does not pay a query for it.
        # Best effort: before migrations (or without a database) the first request simply asks instead.
        from plane.roles.middleware import refresh_field_rules_memo
        from django.db.models.signals import post_save

        from plane.roles.models import ItemRestriction
        from plane.roles.restrictions import forget_no_restrictions

        post_save.connect(forget_no_restrictions, sender=ItemRestriction, dispatch_uid="gac_forget_no_restrictions")

        try:
            refresh_field_rules_memo()
        except Exception:
            pass
