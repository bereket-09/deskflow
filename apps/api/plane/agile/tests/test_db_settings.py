# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from django.db import connection


@pytest.mark.django_db
def test_postgres_jit_is_off_for_app_connections():
    # JIT compiling cost ~1 s per call on Plane's annotated list queries (modules list: 1.1 s of 1.25 s)
    with connection.cursor() as cur:
        cur.execute("SHOW jit")
        assert cur.fetchone()[0] == "off"
