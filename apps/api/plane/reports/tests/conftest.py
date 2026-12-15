# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from plane.db.models import (
    Cycle,
    CycleIssue,
    Estimate,
    EstimatePoint,
    Issue,
    IssueActivity,
    Project,
    ProjectMember,
    State,
    User,
    Workspace,
    WorkspaceMember,
)
from plane.tests.conftest import django_db_setup  # noqa: F401
from plane.tests.conftest_external import mock_celery, mock_redis  # noqa: F401


@pytest.fixture(autouse=True)
def _no_celery(mock_celery):  # noqa: F811
    yield


def make_user(email):
    user = User.objects.create(email=email, username=email.replace("@", "_").replace(".", "_"))
    user.set_password("pw-123456789")
    user.save()
    return user


def client_for(user):
    client = APIClient()
    client.force_login(user)
    return client


def set_created_at(model_cls, obj, dt):
    model_cls.all_objects.filter(pk=obj.pk).update(created_at=dt)
    obj.refresh_from_db()


def add_cycle_activity(project, ws, issue, cycle, when, verb="created", old_cycle=None):
    act = IssueActivity.objects.create(
        issue=issue,
        project=project,
        workspace=ws,
        field="cycles",
        verb=verb,
        old_identifier=old_cycle.id if old_cycle else (cycle.id if verb == "deleted" else None),
        new_identifier=cycle.id if verb != "deleted" else None,
        old_value=old_cycle.name if old_cycle else "",
        new_value=cycle.name if verb != "deleted" else "",
    )
    set_created_at(IssueActivity, act, when)
    return act


def add_state_activity(project, ws, issue, old_state, new_state, when):
    act = IssueActivity.objects.create(
        issue=issue,
        project=project,
        workspace=ws,
        field="state",
        verb="updated",
        old_identifier=old_state.id if old_state else None,
        new_identifier=new_state.id if new_state else None,
        old_value=old_state.name if old_state else "",
        new_value=new_state.name if new_state else "",
    )
    set_created_at(IssueActivity, act, when)
    return act


@pytest.fixture
def world(db):
    alice = make_user("alice@reports.test")
    admin = make_user("admin@reports.test")
    outsider = make_user("eve@reports.test")
    guest = make_user("guest@reports.test")

    ws = Workspace.objects.create(name="Team", owner=admin, slug="reports-team")
    for user, role in ((alice, 15), (admin, 20), (outsider, 15), (guest, 5)):
        WorkspaceMember.objects.create(workspace=ws, member=user, role=role)

    project = Project.objects.create(name="Apps", identifier="APP", workspace=ws, cycle_view=True)
    other = Project.objects.create(name="Secret", identifier="SEC", workspace=ws, cycle_view=True)
    for user, role in ((alice, 15), (admin, 20), (guest, 5)):
        ProjectMember.objects.create(project=project, member=user, role=role, workspace=ws)
    ProjectMember.objects.create(project=other, member=admin, role=20, workspace=ws)

    backlog = State.objects.create(name="Backlog", group="backlog", project=project, workspace=ws)
    todo = State.objects.create(name="Todo", group="unstarted", project=project, workspace=ws, default=True)
    doing = State.objects.create(name="In Progress", group="started", project=project, workspace=ws)
    done = State.objects.create(name="Done", group="completed", project=project, workspace=ws)
    cancelled = State.objects.create(name="Cancelled", group="cancelled", project=project, workspace=ws)
    State.objects.create(name="Todo", group="unstarted", project=other, workspace=ws, default=True)

    estimate = Estimate.objects.create(name="Points", type="points", project=project, workspace=ws)
    points = {
        v: EstimatePoint.objects.create(estimate=estimate, key=i, value=str(v), project=project, workspace=ws)
        for i, v in enumerate((1, 2, 3, 5, 8))
    }

    now = timezone.now().replace(hour=12, minute=0, second=0, microsecond=0)
    other_cycle = Cycle.objects.create(
        name="Other",
        project=other,
        workspace=ws,
        owned_by=admin,
        start_date=now - timedelta(days=5),
        end_date=now + timedelta(days=2),
    )

    def make_issue(name, state=todo, point=None, created_at=None, completed_at=None, proj=project):
        obj = Issue.objects.create(
            name=name,
            project=proj,
            workspace=ws,
            state=state,
            estimate_point=points[point] if point else None,
        )
        updates = {}
        if created_at is not None:
            updates["created_at"] = created_at
        if completed_at is not None:
            updates["completed_at"] = completed_at
        if updates:
            Issue.all_objects.filter(pk=obj.pk).update(**updates)
            obj.refresh_from_db()
        return obj

    def attach(issue, cycle, when=None):
        ci = CycleIssue.objects.create(issue=issue, cycle=cycle, project=project, workspace=ws)
        if when is not None:
            set_created_at(CycleIssue, ci, when)
        return ci

    return {
        "ws": ws,
        "project": project,
        "other": other,
        "other_cycle": other_cycle,
        "alice": alice,
        "admin": admin,
        "outsider": outsider,
        "guest": guest,
        "backlog": backlog,
        "todo": todo,
        "doing": doing,
        "done": done,
        "cancelled": cancelled,
        "points": points,
        "now": now,
        "issue": make_issue,
        "attach": attach,
    }


def url(w, path):
    return f"/api/reports/workspaces/{w['ws'].slug}/projects/{w['project'].id}/{path}"
