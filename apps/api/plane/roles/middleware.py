# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Granular access control hooks that must apply to every API view, old and new.

1. Restricted items: any URL that carries an `issue_id` (comments, links, activity, worklogs, checklists...)
   answers 404 when that item is restricted and the person is not on its allow-list. The item itself is already
   hidden by the Issue managers; this closes the sub-resources reachable by a guessed id.
2. Hidden fields: work item dicts in JSON responses lose the fields the person's custom role hides.
"""

import json
import time

from django.core.cache import cache
from django.db.models.signals import post_delete, post_save
from django.http import JsonResponse
from rest_framework.exceptions import NotFound, PermissionDenied

from plane.roles import guards


_EPOCH_KEY = "gac:field_rules_epoch"
_STALE = object()
_memo = {"epoch": _STALE, "value": False}


def _epoch():
    try:
        return cache.get(_EPOCH_KEY)
    except Exception:  # cache down: never trust the memo
        return _STALE


def refresh_field_rules_memo():
    """Ask the database whether any custom role restricts fields (see _any_field_rules)."""
    from plane.roles.models import Role

    from plane.roles.models import BuiltinRoleRules

    _memo["value"] = (
        Role.objects.exclude(field_rules={}).exists() or BuiltinRoleRules.objects.exclude(field_rules={}).exists()
    )
    _memo["epoch"] = _epoch()


def _any_field_rules():
    """Does any custom role restrict fields? Remembered in this process and re-read only when a role is saved or
    deleted anywhere (the shared cache holds a change marker), so ordinary requests pay no database query."""
    if _memo["epoch"] is _STALE or _epoch() != _memo["epoch"]:
        refresh_field_rules_memo()
    return _memo["value"]


def reset_field_rules_cache(**_kwargs):
    try:
        cache.set(_EPOCH_KEY, time.time(), None)
    except Exception:
        pass
    _memo["epoch"] = _STALE


class GranularAccessMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return None  # API-key requests are checked by BaseAPIView.initial once DRF has authenticated them
        try:
            guards.check_restricted_item(user, view_kwargs)
            if request.method in guards.WRITE_METHODS and _any_field_rules() and guards.WORK_ITEM_PATH.search(request.path):
                guards.check_field_writes(user, request.method, request.path, view_kwargs, _json_body(request))
        except NotFound:
            return JsonResponse({"error": "Work item not found"}, status=404)
        except PermissionDenied as exc:
            return JsonResponse({"error": str(exc.detail)}, status=403)
        if request.method == "GET" and request.GET and view_kwargs.get("project_id") and _any_field_rules():
            clean = guards.strip_hidden_field_params(user, request.method, view_kwargs, request.GET)
            if clean is not None:
                request.GET = clean
        return None

    def process_template_response(self, request, response):
        data = getattr(response, "data", None)
        user = getattr(request, "user", None)
        if data is None or user is None or not user.is_authenticated or not isinstance(data, (dict, list)):
            return response
        if not _any_field_rules():
            return response
        from plane.roles import services

        hidden_by_project = {}

        def hidden(project_id):
            if project_id not in hidden_by_project:
                hidden_by_project[project_id] = services.hidden_api_keys(user, project_id)
            return hidden_by_project[project_id]

        def walk(node):
            if isinstance(node, list):
                for item in node:
                    walk(item)
            elif isinstance(node, dict):
                project_id = node.get("project_id") or node.get("project")  # the external API says "project"
                if "sequence_id" in node and project_id and not isinstance(project_id, (dict, list)):
                    for key in hidden(str(project_id)):
                        node.pop(key, None)
                for value in node.values():
                    if isinstance(value, (list, dict)):
                        walk(value)

        walk(data)
        return response


def _json_body(request):
    if "json" not in (request.content_type or ""):
        return None
    try:
        return json.loads(request.body or b"null")
    except (ValueError, UnicodeDecodeError):
        return None


def _connect_signals():
    from plane.roles.models import BuiltinRoleRules, Role

    for model in (Role, BuiltinRoleRules):
        post_save.connect(reset_field_rules_cache, sender=model, dispatch_uid=f"gac_reset_save_{model.__name__}")
        post_delete.connect(reset_field_rules_cache, sender=model, dispatch_uid=f"gac_reset_delete_{model.__name__}")


_connect_signals()
