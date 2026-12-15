# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""End to end: activities -> routing -> HTTP POST, received by a local fake Slack webhook (nothing leaves the machine)."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from plane.db.models import IssueActivity, IssueComment, Project, ProjectMember, State
from plane.slackbridge import tasks
from plane.slackbridge.models import SlackChannelHook
from plane.support.services.sla_alerts import send_sla_alert
from plane.support.tests.conftest import agent, setup  # noqa: F401  (fixtures)

from .conftest import make_user


class Receiver:
    def __init__(self):
        self.posts = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                outer.posts.append((self.path, json.loads(body)))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"ok")

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def url(self, path):
        return f"http://127.0.0.1:{self.server.server_port}{path}"

    def texts(self, path):
        return [json.dumps(p) for pth, p in self.posts if pth == path]

    def close(self):
        self.server.shutdown()


@pytest.fixture
def receiver():
    r = Receiver()
    yield r
    r.close()


@pytest.fixture(autouse=True)
def _sync_delivery(_no_celery):
    """Run send_slack_message inline instead of through Celery."""

    def run(*a, **k):
        if len(a) == 2 and isinstance(a[1], dict) and "text" in a[1]:
            tasks.send_slack_message.run(*a)

    _no_celery.side_effect = run


def hook_for(project, url, **kw):
    hook = SlackChannelHook(project=project, name="chan", events=kw.pop("events", ["created", "state_changed", "commented"]), **kw)
    hook.webhook_url = url
    hook.save()
    return hook


def act(issue, **kw):
    kw.setdefault("verb", "updated")
    kw.setdefault("epoch", 1.0)
    return IssueActivity.objects.create(issue=issue, project=issue.project, workspace=issue.workspace, **kw)


@pytest.mark.django_db
def test_events_are_posted_to_each_projects_channel(setup, agent, receiver):  # noqa: F811
    s = setup
    other = Project.objects.create(name="Internal", identifier="INT", workspace=s.ws)
    other_state = State.objects.create(name="Open", group="unstarted", project=other, workspace=s.ws, default=True)
    from plane.db.models import Issue

    other_issue = Issue.objects.create(name="Rotate certs", project=other, workspace=s.ws, state=other_state)
    hook_for(s.project, receiver.url("/sup"))
    hook_for(other, receiver.url("/int"))
    issue = s.alice_ticket.issue
    for a in (
        act(issue, verb="created"),
        act(issue, field="state", old_value="Open", new_value="Done"),
        act(other_issue, verb="created"),
    ):
        tasks.route_activities([a])
    sup = receiver.texts("/sup")
    assert len(sup) == 2
    assert "New work item" in sup[0] and "SUP-1" in sup[0] and "Acme: SMS not delivered" in sup[0]
    assert "Status changed" in sup[1] and "Open" in sup[1] and "Done" in sup[1]
    internal = receiver.texts("/int")
    assert len(internal) == 1 and "INT-1" in internal[0] and "SUP-" not in internal[0]


@pytest.mark.django_db
def test_internal_comments_never_reach_a_customer_board_channel(setup, agent, receiver):  # noqa: F811
    s = setup
    customer = s.alice_user
    ProjectMember.objects.create(project=s.project, member=customer, role=5, workspace=s.ws)  # customer on the board
    hook_for(s.project, receiver.url("/sup"))
    issue = s.alice_ticket.issue
    public = IssueComment.objects.create(
        issue=issue, project=s.project, workspace=s.ws, actor=agent, access="EXTERNAL", comment_html="<p>We are on it</p>"
    )
    private = IssueComment.objects.create(
        issue=issue, project=s.project, workspace=s.ws, actor=agent, access="INTERNAL", comment_html="<p>SECRET-NOTE do not tell</p>"
    )
    for comment in (public, private):
        tasks.route_activities([act(issue, verb="created", field="comment", issue_comment=comment, actor=agent)])
    posted = receiver.texts("/sup")
    assert len(posted) == 1 and "We are on it" in posted[0]
    assert not any("SECRET-NOTE" in p for p in posted)


@pytest.mark.django_db
def test_internal_comments_still_post_on_internal_projects(setup, agent, receiver):  # noqa: F811
    s = setup  # nobody on the board is a customer
    hook_for(s.project, receiver.url("/sup"))
    issue = s.alice_ticket.issue
    private = IssueComment.objects.create(
        issue=issue, project=s.project, workspace=s.ws, actor=agent, access="INTERNAL", comment_html="<p>team note</p>"
    )
    tasks.route_activities([act(issue, verb="created", field="comment", issue_comment=private, actor=agent)])
    assert len(receiver.texts("/sup")) == 1 and "team note" in receiver.texts("/sup")[0]


@pytest.mark.django_db
def test_sla_breach_is_posted_with_the_right_text(setup, agent, receiver):  # noqa: F811
    from plane.support.models import SLACalendar, SLAPolicy, SLATarget
    from plane.support.services.sla import refresh_sla

    s = setup
    hook_for(s.project, receiver.url("/sup"), events=["created"])  # event list does not gate SLA alerts
    ticket = s.alice_ticket
    cal = SLACalendar.objects.create(workspace=s.ws, name="24/7", is_24x7=True)
    p = SLAPolicy.objects.create(workspace=s.ws, name="P", calendar=cal)
    SLATarget.objects.create(policy=p, priority="none", tier="", first_response_minutes=1, resolution_minutes=2)
    refresh_sla(ticket)
    send_sla_alert(ticket, "first_response", "breach")
    posted = receiver.texts("/sup")
    assert len(posted) == 1
    assert "SUP-1 breached its first response SLA" in posted[0] and "/team/browse/SUP-1/" in posted[0]
