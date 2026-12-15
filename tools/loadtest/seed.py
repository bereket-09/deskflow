# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
"""Seed (or remove) a throw-away load-test workspace. NEVER touches workspace "ops".

Run inside the API container:
  docker exec -e LT_ITEMS=50000 -e LT_USERS=200 plane-api-1 sh -c 'python manage.py shell < /code/../tools/loadtest/seed.py'
(copy the file in with `docker cp tools/loadtest/seed.py plane-api-1:/tmp/seed.py` and use `< /tmp/seed.py`)
  LT_ACTION=cleanup  removes everything created here.
Writes /tmp/loadtest_sessions.json (session cookies per user) for load.py.
Defaults are tiny (300 items, 5 users). Use a separate database for the full 50k / 200 run, see README.md.
"""

import json
import os
import random
import uuid

from django.contrib.sessions.backends.db import SessionStore  # noqa: F401  (plane SessionStore used below)
from django.utils import timezone

from plane.db.models import Issue, Project, ProjectMember, State, User, Workspace, WorkspaceMember
from plane.db.models.session import SessionStore as PlaneSessionStore

SLUG = os.environ.get("LT_SLUG", "loadtest")
assert SLUG != "ops", "refusing to touch ops"
ITEMS = int(os.environ.get("LT_ITEMS", "300"))
USERS = int(os.environ.get("LT_USERS", "5"))
ACTION = os.environ.get("LT_ACTION", "seed")
DOMAIN = "loadtest.invalid"

if ACTION == "cleanup":
    ws = Workspace.objects.filter(slug=SLUG).first()
    if ws:
        # hard delete every row of the workspace in every table that has a workspace_id column.
        # session_replication_role=replica skips FK checks (needs a superuser DB role, true for the dev compose).
        from django.db import connection, transaction

        with transaction.atomic(), connection.cursor() as c:
            c.execute("set local session_replication_role = replica")
            c.execute("select table_name from information_schema.columns where column_name='workspace_id' and table_schema='public'")
            for (table,) in c.fetchall():
                c.execute(f'delete from "{table}" where workspace_id=%s', [ws.pk])
            c.execute("delete from workspaces where id=%s", [ws.pk])
    ids = list(User.objects.filter(email__endswith="@" + DOMAIN).values_list("pk", flat=True))
    from plane.db.models import Profile, Session

    Session.objects.filter(user_id__in=[str(i) for i in ids]).delete()
    Profile.objects.filter(user_id__in=ids).delete()
    User.objects.filter(pk__in=ids).delete()
    print("cleaned up", SLUG)
else:
    users = []
    for i in range(USERS):
        u, _ = User.objects.get_or_create(email=f"lt{i}@{DOMAIN}", defaults={"username": f"lt_{i}_{uuid.uuid4().hex[:6]}"})
        users.append(u)
    ws, _ = Workspace.objects.get_or_create(slug=SLUG, defaults={"name": "Load test", "owner": users[0]})
    for u in users:
        WorkspaceMember.objects.get_or_create(workspace=ws, member=u, defaults={"role": 15})
    project, _ = Project.objects.get_or_create(workspace=ws, identifier="LT", defaults={"name": "Load test"})
    for u in users:
        ProjectMember.objects.get_or_create(project=project, member=u, workspace=ws, defaults={"role": 15})
    states = [State.objects.get_or_create(project=project, workspace=ws, name=n, defaults={"group": g, "sequence": 15000 + k * 10000})[0]
              for k, (n, g) in enumerate([("Todo", "unstarted"), ("In Progress", "started"), ("Done", "completed")])]
    start = (Issue.objects.filter(project=project).count()) + 1
    batch = []
    for n in range(start, start + ITEMS):
        batch.append(Issue(name=f"Load item {n}", workspace_id=ws.pk, project_id=project.pk, state=random.choice(states),
                           sequence_id=n, sort_order=n * 65535, priority=random.choice(["low", "medium", "high", "urgent", "none"])))
        if len(batch) == 2000:
            Issue.objects.bulk_create(batch)
            batch = []
    if batch:
        Issue.objects.bulk_create(batch)
    out = {"slug": SLUG, "project_id": str(project.pk), "cookie_name": "session-id", "sessions": []}
    for u in users:
        s = PlaneSessionStore()
        s["_auth_user_id"] = str(u.pk)
        s["_auth_user_backend"] = "django.contrib.auth.backends.ModelBackend"
        s["_auth_user_hash"] = u.get_session_auth_hash()
        s.create()
        out["sessions"].append(s.session_key)
    json.dump(out, open("/tmp/loadtest_sessions.json", "w"))
    print("seeded", SLUG, "items:", Issue.objects.filter(project=project).count(), "users:", len(users))
