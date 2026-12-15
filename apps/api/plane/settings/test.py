# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Test Settings"""

from .common import *  # noqa

DEBUG = True

# Send it in a dummy outbox
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

INSTALLED_APPS.append(  # noqa
    "plane.tests"
)

# Tests manage their own connections
for _db in DATABASES.values():  # noqa
    _db["CONN_MAX_AGE"] = 0
    _db["CONN_HEALTH_CHECKS"] = False

# fork: parallel test runs (several agents/devs at once) each get their own test database
import os as _os  # noqa: E402

for _db in DATABASES.values():  # noqa
    _db.setdefault("TEST", {})["NAME"] = _os.environ.get("TEST_DB_NAME", "test_plane")

# fork: the per-user API throttle would make bulk tests flaky
REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["user"] = "100000/minute"  # noqa
REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["anon"] = "100000/minute"  # noqa
