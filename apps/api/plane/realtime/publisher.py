# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Publish project events to Redis for the live server (apps/live) to stream to browsers over SSE."""

import json
import logging
import sys
import threading

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

CHANNEL_PREFIX = "plane:project:"

# When one commit carries several kinds of change for one work item, the event type is the strongest of them
# and `kinds` lists all of them.
PRIORITY = {"issue.deleted": 5, "issue.created": 4, "comment": 3, "worklog": 3, "sprint": 3, "issue.updated": 1}

_local = threading.local()


def is_enabled():
    flag = getattr(settings, "REALTIME_ENABLED", None)
    if flag is not None:
        return bool(flag)
    if "pytest" in sys.modules:
        return False
    return bool(getattr(settings, "REDIS_URL", None))


def _restricted(issue_id):
    """Events go to every project follower and the live server cannot filter per reader, so a restricted work item
    publishes nothing (people who may see it pick the change up on their next fetch)."""
    from plane.roles.restrictions import is_restricted

    return is_restricted(issue_id)


def channel_for(project_id):
    return f"{CHANNEL_PREFIX}{project_id}"


_client = None


def _redis():
    """One shared client (and connection pool): redis_instance() opens a new connection on every call."""
    global _client
    if _client is None:
        from plane.settings.redis import redis_instance

        _client = redis_instance()
    return _client


def _publish(event):
    _redis().publish(channel_for(event["project_id"]), json.dumps(event))


def _pending():
    if not hasattr(_local, "pending"):
        _local.pending = {}
    return _local.pending


def _flush():
    pending, _local.pending = _pending(), {}
    for event in pending.values():
        try:
            _publish(event)
        except Exception:  # live updates must never break a write
            logger.warning("realtime: could not publish %s", event.get("type"), exc_info=True)


def _flush_registered():
    return any(fn is _flush for _, fn, *_ in connection.run_on_commit)


def enqueue(event_type, project_id, issue_id, actor_id=None):
    """Queue one event; duplicates for the same work item inside one transaction collapse into one event."""
    try:
        if not is_enabled() or not project_id or not issue_id or _restricted(issue_id):
            return
        registered = _flush_registered()
        if not registered:
            _local.pending = {}  # leftovers from a rolled-back transaction
        pending = _pending()
        key = (str(project_id), str(issue_id))
        current = pending.get(key)
        if current is None:
            pending[key] = {
                "type": event_type,
                "kinds": [event_type],
                "project_id": key[0],
                "issue_id": key[1],
                "actor_id": str(actor_id) if actor_id else None,
                "at": timezone.now().isoformat(),
            }
        else:
            if event_type not in current["kinds"]:
                current["kinds"].append(event_type)
            if PRIORITY.get(event_type, 0) > PRIORITY.get(current["type"], 0):
                current["type"] = event_type
            if actor_id and not current["actor_id"]:
                current["actor_id"] = str(actor_id)
        if not registered:
            transaction.on_commit(_flush)
    except Exception:
        logger.warning("realtime: could not queue event", exc_info=True)


def publish_now(event_type, project_id, issue_id, actor_id=None):
    """Publish straight away (used from Celery, where there is no request transaction)."""
    try:
        if not is_enabled() or not project_id or not issue_id or _restricted(issue_id):
            return
        _publish(
            {
                "type": event_type,
                "kinds": [event_type],
                "project_id": str(project_id),
                "issue_id": str(issue_id),
                "actor_id": str(actor_id) if actor_id else None,
                "at": timezone.now().isoformat(),
            }
        )
    except Exception:
        logger.warning("realtime: could not publish %s", event_type, exc_info=True)
