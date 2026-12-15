# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Threaded replies on work-item comments, and who is notified about them.

* A reply is a comment whose ``parent`` is a top-level comment; replying to a reply attaches to the
  same top-level comment (one level of nesting).
* Deleting a top-level comment that has replies keeps the thread: the comment is emptied and marked
  deleted, and goes away together with its last reply.
* A reply notifies the author of the comment replied to and everyone else in the thread, never the
  replier, never someone outside the project, never a restricted Guest who cannot see the work item.
"""

import json
from uuid import uuid4

import pytest
from django.core.serializers.json import DjangoJSONEncoder
from rest_framework import status
from rest_framework.test import APIClient

from plane.app.serializers import IssueActivitySerializer
from plane.bgtasks.notification_task import notifications
from plane.db.models import (
    Issue,
    IssueActivity,
    IssueComment,
    Notification,
    Project,
    ProjectMember,
    State,
    User,
    WorkspaceMember,
)

COMMENTS = "/api/workspaces/{slug}/projects/{project_id}/issues/{issue_id}/comments/"
COMMENT = COMMENTS + "{pk}/"
NOTIFICATIONS = "/api/workspaces/{slug}/users/notifications/"
UNREAD = "/api/workspaces/{slug}/users/notifications/unread/"


def _user(name, ws, project, role):
    user = User.objects.create(
        email=f"{name}-{uuid4().hex[:6]}@plane.so", username=f"{name}_{uuid4().hex[:8]}", first_name=name
    )
    user.set_password("test-password")
    user.save()
    WorkspaceMember.objects.create(workspace=ws, member=user, role=role)
    if project is not None:
        ProjectMember.objects.create(project=project, member=user, workspace=ws, role=role)
    return user


def _client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.fixture
def project(db, workspace, create_user):
    project = Project.objects.create(name="Replies", identifier="RP", workspace=workspace, created_by=create_user)
    ProjectMember.objects.create(project=project, member=create_user, workspace=workspace, role=20)
    State.objects.create(name="Todo", project=project, workspace=workspace, group="unstarted", default=True)
    return project


@pytest.fixture
def issue(db, workspace, project, create_user):
    issue = Issue(name="Thread me", project=project, workspace=workspace)
    issue.save(created_by_id=create_user.id)
    return issue


@pytest.fixture
def ann(workspace, project):
    return _user("ann", workspace, project, 15)


@pytest.fixture
def bob(workspace, project):
    return _user("bob", workspace, project, 15)


@pytest.fixture
def cat(workspace, project):
    return _user("cat", workspace, project, 15)


def _url(workspace, project, issue, pk=None):
    base = COMMENT if pk else COMMENTS
    return base.format(slug=workspace.slug, project_id=project.id, issue_id=issue.id, pk=pk)


def _post(user, workspace, project, issue, html, parent=None, access=None):
    payload = {"comment_html": html}
    if parent is not None:
        payload["parent"] = str(parent)
    if access:
        payload["access"] = access
    return _client(user).post(_url(workspace, project, issue), payload, format="json")


def _fan_out(comment, actor):
    """Run the notification task for a comment the way the activity task would."""
    activity = IssueActivity.objects.create(
        issue=comment.issue,
        project=comment.project,
        workspace=comment.workspace,
        actor=actor,
        verb="created",
        field="comment",
        comment="replied to a comment" if comment.parent_id else "created a comment",
        new_value=comment.comment_html,
        new_identifier=comment.id,
        issue_comment=comment,
        epoch=1,
    )
    notifications(
        type="comment.activity.created",
        issue_id=str(comment.issue_id),
        project_id=str(comment.project_id),
        actor_id=str(actor.id),
        subscriber=True,
        issue_activities_created=json.dumps(IssueActivitySerializer([activity], many=True).data, cls=DjangoJSONEncoder),
        requested_data=json.dumps({"comment_html": comment.comment_html}),
        current_instance=None,
    )


def _received(user):
    return list(Notification.objects.filter(receiver=user).order_by("created_at"))


# ---------------------------------------------------------------- replies through the API


@pytest.mark.contract
def test_reply_is_listed_with_its_parent(db, workspace, project, issue, ann, bob):
    top = _post(ann, workspace, project, issue, "<p>top</p>")
    assert top.status_code == status.HTTP_201_CREATED
    assert top.data["parent"] is None
    reply = _post(bob, workspace, project, issue, "<p>reply</p>", parent=top.data["id"])
    assert reply.status_code == status.HTTP_201_CREATED
    assert str(reply.data["parent"]) == str(top.data["id"])

    listing = _client(ann).get(_url(workspace, project, issue)).data
    by_id = {str(c["id"]): c for c in listing}
    assert str(by_id[str(reply.data["id"])]["parent"]) == str(top.data["id"])
    assert by_id[str(top.data["id"])]["parent"] is None


@pytest.mark.contract
def test_reply_to_a_reply_stays_in_the_same_thread(db, workspace, project, issue, ann, bob, cat):
    top = _post(ann, workspace, project, issue, "<p>top</p>").data
    first = _post(bob, workspace, project, issue, "<p>one</p>", parent=top["id"]).data
    second = _post(cat, workspace, project, issue, "<p>two</p>", parent=first["id"]).data
    assert str(second["parent"]) == str(top["id"])


@pytest.mark.contract
def test_parent_must_belong_to_the_same_work_item(db, workspace, project, issue, ann, bob):
    other = Issue(name="Other", project=project, workspace=workspace)
    other.save(created_by_id=ann.id)
    foreign = _post(ann, workspace, project, other, "<p>elsewhere</p>").data
    response = _post(bob, workspace, project, issue, "<p>sneaky</p>", parent=foreign["id"])
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert not IssueComment.objects.filter(parent_id=foreign["id"]).exists()


@pytest.mark.contract
def test_parent_cannot_be_changed_by_editing(db, workspace, project, issue, ann, bob):
    top = _post(ann, workspace, project, issue, "<p>top</p>").data
    other = _post(ann, workspace, project, issue, "<p>other</p>").data
    reply = _post(bob, workspace, project, issue, "<p>reply</p>", parent=top["id"]).data
    _client(bob).patch(_url(workspace, project, issue, reply["id"]), {"parent": str(other["id"])}, format="json")
    assert str(IssueComment.objects.get(pk=reply["id"]).parent_id) == str(top["id"])


@pytest.mark.contract
def test_reply_takes_the_visibility_of_its_thread(db, workspace, project, issue, ann, bob):
    top = _post(ann, workspace, project, issue, "<p>top</p>", access="INTERNAL").data
    reply = _post(bob, workspace, project, issue, "<p>reply</p>", parent=top["id"], access="EXTERNAL").data
    assert reply["access"] == "INTERNAL"


@pytest.mark.contract
def test_deleting_a_comment_with_replies_keeps_the_thread(db, workspace, project, issue, ann, bob):
    top = _post(ann, workspace, project, issue, "<p>top</p>").data
    reply = _post(bob, workspace, project, issue, "<p>reply</p>", parent=top["id"]).data

    response = _client(ann).delete(_url(workspace, project, issue, top["id"]))
    assert response.status_code == status.HTTP_200_OK
    assert response.data["external_source"] == "comment_deleted"
    assert response.data["comment_html"] == "<p></p>"
    assert IssueComment.objects.filter(pk=reply["id"]).exists()

    # the placeholder cannot be edited back to life
    edit = _client(ann).patch(_url(workspace, project, issue, top["id"]), {"comment_html": "<p>back</p>"}, format="json")
    assert edit.status_code == status.HTTP_400_BAD_REQUEST

    # deleting the last reply removes the placeholder too
    assert _client(bob).delete(_url(workspace, project, issue, reply["id"])).status_code == status.HTTP_204_NO_CONTENT
    assert not IssueComment.objects.filter(pk=top["id"]).exists()


@pytest.mark.contract
def test_deleting_a_comment_without_replies_removes_it(db, workspace, project, issue, ann):
    top = _post(ann, workspace, project, issue, "<p>top</p>").data
    assert _client(ann).delete(_url(workspace, project, issue, top["id"])).status_code == status.HTTP_204_NO_CONTENT
    assert not IssueComment.objects.filter(pk=top["id"]).exists()


# ---------------------------------------------------------------- who is notified


def _thread(workspace, project, issue, ann, bob, cat):
    top = IssueComment.objects.create(issue=issue, project=project, actor=ann, comment_html="<p>top</p>")
    r1 = IssueComment.objects.create(issue=issue, project=project, actor=bob, comment_html="<p>one</p>", parent=top)
    return top, r1


@pytest.mark.contract
def test_reply_notifies_comment_author_and_thread_but_not_replier(db, workspace, project, issue, ann, bob, cat):
    top, _ = _thread(workspace, project, issue, ann, bob, cat)
    second = IssueComment.objects.create(issue=issue, project=project, actor=cat, comment_html="<p>two</p>", parent=top)
    _fan_out(second, cat)

    to_ann = [n for n in _received(ann) if n.sender == "in_app:issue_activities:replied"]
    to_bob = [n for n in _received(bob) if n.sender == "in_app:issue_activities:replied"]
    assert [n.data["issue_activity"]["field"] for n in to_ann] == ["reply"]
    assert [n.data["issue_activity"]["field"] for n in to_bob] == ["thread_reply"]
    assert to_ann[0].triggered_by_id == cat.id
    assert to_ann[0].title == "replied to your comment"
    assert not [n for n in _received(cat) if n.sender == "in_app:issue_activities:replied"]


@pytest.mark.contract
def test_reply_notifies_each_person_once_even_when_subscribed(db, workspace, project, issue, ann, bob, cat):
    from plane.db.models import IssueSubscriber

    top, _ = _thread(workspace, project, issue, ann, bob, cat)
    for user in (ann, bob):
        IssueSubscriber.objects.create(issue=issue, project=project, workspace=workspace, subscriber=user)
    second = IssueComment.objects.create(issue=issue, project=project, actor=cat, comment_html="<p>two</p>", parent=top)
    _fan_out(second, cat)
    assert len(_received(ann)) == 1
    assert len(_received(bob)) == 1


@pytest.mark.contract
def test_mention_in_a_reply_still_notifies_as_a_mention(db, workspace, project, issue, ann, bob, cat):
    top, _ = _thread(workspace, project, issue, ann, bob, cat)
    html = f'<p><mention-component entity_name="user_mention" entity_identifier="{ann.id}"></mention-component> hi</p>'
    second = IssueComment.objects.create(issue=issue, project=project, actor=cat, comment_html=html, parent=top)
    _fan_out(second, cat)
    senders = [n.sender for n in _received(ann)]
    assert senders == ["in_app:issue_activities:mentioned"]


@pytest.mark.contract
def test_reply_never_notifies_someone_outside_the_project(db, workspace, project, issue, ann, bob, cat):
    top, _ = _thread(workspace, project, issue, ann, bob, cat)
    ProjectMember.objects.filter(project=project, member=ann).update(is_active=False)
    second = IssueComment.objects.create(issue=issue, project=project, actor=cat, comment_html="<p>two</p>", parent=top)
    _fan_out(second, cat)
    assert _received(ann) == []
    assert len(_received(bob)) == 1


@pytest.mark.contract
def test_restricted_guest_is_not_notified_about_someone_elses_issue(db, workspace, project, issue, ann, cat):
    guest = _user("gus", workspace, project, 5)
    assert not project.guest_view_all_features
    top = IssueComment.objects.create(issue=issue, project=project, actor=guest, comment_html="<p>top</p>")
    reply = IssueComment.objects.create(issue=issue, project=project, actor=cat, comment_html="<p>r</p>", parent=top)
    _fan_out(reply, cat)
    assert _received(guest) == []


@pytest.mark.contract
def test_guest_is_notified_about_a_reply_on_their_own_issue(db, workspace, project, ann, cat):
    guest = _user("gus", workspace, project, 5)
    own = Issue(name="Mine", project=project, workspace=workspace)
    own.save(created_by_id=guest.id)
    top = IssueComment.objects.create(issue=own, project=project, actor=guest, comment_html="<p>top</p>")
    reply = IssueComment.objects.create(issue=own, project=project, actor=cat, comment_html="<p>r</p>", parent=top)
    _fan_out(reply, cat)
    assert [n.data["issue_activity"]["field"] for n in _received(guest)] == ["reply"]


@pytest.mark.contract
def test_inbox_hides_notifications_of_projects_the_user_left(db, workspace, project, issue, ann, bob, cat):
    top, _ = _thread(workspace, project, issue, ann, bob, cat)
    second = IssueComment.objects.create(issue=issue, project=project, actor=cat, comment_html="<p>two</p>", parent=top)
    _fan_out(second, cat)
    url = NOTIFICATIONS.format(slug=workspace.slug)
    assert len(_client(ann).get(url).data) == 1
    assert _client(ann).get(UNREAD.format(slug=workspace.slug)).data["total_unread_notifications_count"] == 1

    ProjectMember.objects.filter(project=project, member=ann).update(is_active=False)
    assert _client(ann).get(url).data == []
    assert _client(ann).get(UNREAD.format(slug=workspace.slug)).data["total_unread_notifications_count"] == 0


# ---------------------------------------------------------------- fork features


@pytest.mark.contract
def test_worklog_activity_notifies_assignee_and_creator_not_the_logger(db, workspace, project, issue, ann, bob, create_user):
    from plane.bgtasks.notification_task import FORK_NOTIFY_FIELDS  # noqa: F401
    from plane.db.models import IssueAssignee

    IssueAssignee.objects.create(issue=issue, assignee=ann, project=project, workspace=workspace)
    activity = IssueActivity.objects.create(
        issue=issue, project=project, workspace=workspace, actor=bob, verb="created", field="worklog",
        comment="logged 2h", new_value="2h", epoch=1,
    )
    notifications(
        type="fork.activity.created",
        issue_id=str(issue.id),
        project_id=str(project.id),
        actor_id=str(bob.id),
        subscriber=False,
        issue_activities_created=json.dumps(IssueActivitySerializer([activity], many=True).data, cls=DjangoJSONEncoder),
        requested_data=None,
        current_instance=None,
    )
    assert [n.title for n in _received(ann)] == ["logged 2h"]
    assert [n.title for n in _received(create_user)] == ["logged 2h"]  # creator
    assert _received(bob) == []


@pytest.mark.contract
def test_customer_ticket_notifies_project_admins(db, workspace, project, issue, ann):
    from plane.bgtasks.notification_task import notify_support_ticket

    notify_support_ticket(str(issue.id), "created", "Acme Ltd")
    got = Notification.objects.filter(entity_identifier=issue.id)
    assert {n.receiver_id for n in got} == {pm.member_id for pm in ProjectMember.objects.filter(project=project, role=20)}
    assert got[0].data["issue_activity"]["field"] == "support_ticket"
    assert got[0].triggered_by_id is None
