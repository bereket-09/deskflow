# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from datetime import datetime, time, timedelta
from unittest.mock import MagicMock, patch

import pytest
import pytz
import requests
from celery.signals import task_postrun

from plane.db.models import IssueActivity, IssueAssignee, IssueLabel, Label, Notification
from plane.slackbridge import messages, tasks
from plane.slackbridge.models import DueReminderLog, DueReminderSetting, SlackChannelHook
from plane.slackbridge.tasks import dispatch_issue_events, run_due_reminders

from .conftest import WEBHOOK, client_for, hooks_url, make_hook, make_user


def activity(world, **kw):
    kw.setdefault("verb", "updated")
    kw.setdefault("epoch", 1.0)
    return IssueActivity.objects.create(
        issue=world["issue"], project=world["project"], workspace=world["ws"], actor=world["admin"], **kw
    )


def sent(mock_celery):
    return [c for c in mock_celery.call_args_list]


# ---------------------------------------------------------------- messages


@pytest.mark.django_db
def test_message_formatting(world, settings):
    settings.WEB_URL = "https://plane.example.com/"
    msg = messages.build_issue_message("state_changed", world["issue"], actor=world["admin"], old_value="Todo", new_value="Done")
    text = str(msg["blocks"])
    assert "https://plane.example.com/team/browse/APP-1/" in text
    assert "APP-1" in msg["text"]
    assert "Fix &lt;login&gt; &amp; more" in text  # slack control characters escaped
    assert "*Todo* → *Done*" in text
    assert "alice" in text and "High" in text and "Todo" in text
    assert msg["blocks"][-1]["type"] == "actions"


@pytest.mark.django_db
def test_message_for_urgent_and_due(world):
    urgent = messages.build_issue_message("priority_urgent", world["issue"], actor=world["admin"])
    assert "Urgent" in str(urgent["blocks"])
    due = messages.build_issue_message("overdue", world["issue"], due_text="Overdue by 2 days (due 2026-01-01)")
    assert "Overdue by 2 days" in str(due["blocks"])


# --------------------------------------------------------- event routing


@pytest.mark.django_db
def test_state_change_routed_to_matching_hook(world, _no_celery):
    hook = make_hook(world)
    act = activity(world, field="state", old_value="Todo", new_value="Done")
    assert tasks.route_activities([act]) == 1
    args = _no_celery.call_args.args
    assert args[0] == str(hook.id)
    assert "*Todo* → *Done*" in str(args[1]["blocks"])


@pytest.mark.django_db
def test_event_filtering(world, _no_celery):
    make_hook(world, events=["commented"])  # not subscribed to state changes
    make_hook(world, events=["state_changed"], is_active=False)
    act = activity(world, field="state", old_value="Todo", new_value="Done")
    assert tasks.route_activities([act]) == 0


@pytest.mark.django_db
def test_priority_filter(world, _no_celery):
    make_hook(world, priorities=["urgent"])  # issue is high
    act = activity(world, field="state", old_value="Todo", new_value="Done")
    assert tasks.route_activities([act]) == 0
    make_hook(world, priorities=["high", "urgent"], name="b")
    assert tasks.route_activities([act]) == 1


@pytest.mark.django_db
def test_label_filter_is_case_insensitive(world, _no_celery):
    make_hook(world, labels=["Backend"])
    act = activity(world, field="state", old_value="Todo", new_value="Done")
    assert tasks.route_activities([act]) == 0
    label = Label.objects.create(name="backend", project=world["project"], workspace=world["ws"])
    IssueLabel.objects.create(issue=world["issue"], label=label, project=world["project"], workspace=world["ws"])
    assert tasks.route_activities([act]) == 1


@pytest.mark.django_db
def test_created_assigned_commented_and_urgent(world, _no_celery):
    make_hook(world, events=["created", "assigned", "commented", "priority_urgent"])
    world["issue"].priority = "urgent"
    world["issue"].save()
    created = activity(world, verb="created", comment="created the issue")
    assert tasks.route_activities([created]) == 2  # created + urgent
    assigned = activity(world, field="assignees", old_value="", new_value="alice", new_identifier=world["alice"].id)
    unassigned = activity(world, field="assignees", old_value="alice", new_value="")
    assert tasks.route_activities([assigned, unassigned]) == 1
    comment = activity(world, verb="created", field="comment", new_value="<p>hi</p>")
    assert tasks.route_activities([comment]) == 1
    prio = activity(world, field="priority", old_value="high", new_value="urgent")
    assert tasks.route_activities([prio]) == 1
    low = activity(world, field="priority", old_value="urgent", new_value="low")
    assert tasks.route_activities([low]) == 0


@pytest.mark.django_db
def test_dispatch_by_epoch_only_uses_that_batch(world, _no_celery):
    make_hook(world)
    activity(world, field="state", old_value="Todo", new_value="Done", epoch=5.0)
    activity(world, field="state", old_value="Done", new_value="Todo", epoch=6.0)
    assert dispatch_issue_events(str(world["issue"].id), 5.0) == 1


@pytest.mark.django_db
def test_postrun_signal_queues_dispatch(world, _no_celery):
    sender = MagicMock()
    sender.name = "plane.bgtasks.issue_activities_task.issue_activity"
    task_postrun.send(sender=sender, task_id="x", task=sender, args=(), kwargs={"issue_id": "abc", "epoch": 3.0})
    assert _no_celery.call_args.args == ("abc", 3.0)
    _no_celery.reset_mock()
    other = MagicMock()
    other.name = "plane.bgtasks.something_else"
    task_postrun.send(sender=other, task_id="x", task=other, args=(), kwargs={"issue_id": "abc", "epoch": 3.0})
    _no_celery.assert_not_called()


# ---------------------------------------------------------------- delivery


@pytest.mark.django_db
def test_send_uses_timeout_and_records_status(world):
    hook = make_hook(world)
    with patch("plane.slackbridge.tasks.requests.post") as post:
        post.return_value = MagicMock(status_code=200, text="ok")
        tasks.send_slack_message.run(str(hook.id), {"text": "hi"})
    assert post.call_args.args[0] == WEBHOOK
    assert post.call_args.kwargs["timeout"] == 5
    hook.refresh_from_db()
    assert hook.last_status == "ok" and hook.last_sent_at is not None


@pytest.mark.django_db
def test_send_retries_on_server_error_and_records_final_failure(world):
    hook = make_hook(world)
    with patch("plane.slackbridge.tasks.requests.post", return_value=MagicMock(status_code=503, text="down")):
        with patch.object(tasks.send_slack_message, "retry", side_effect=RuntimeError("retry")) as retry:
            with pytest.raises(RuntimeError):
                tasks.send_slack_message.run(str(hook.id), {"text": "hi"})
    retry.assert_called_once()
    with patch("plane.slackbridge.tasks.requests.post", return_value=MagicMock(status_code=404, text="no_service")):
        tasks.send_slack_message.run(str(hook.id), {"text": "hi"})  # 4xx: no retry
    hook.refresh_from_db()
    assert hook.last_status == "error" and "404" in hook.last_error
    with patch("plane.slackbridge.tasks.requests.post", side_effect=requests.ConnectionError("boom")):
        with patch.object(tasks.send_slack_message, "retry", side_effect=RuntimeError("retry")):
            with pytest.raises(RuntimeError):
                tasks.send_slack_message.run(str(hook.id), {"text": "hi"})


# --------------------------------------------------------------------- API


@pytest.mark.django_db
def test_create_hook_masks_and_encrypts_url(world):
    r = client_for(world["admin"]).post(
        hooks_url(world), {"name": "eng", "webhook_url": WEBHOOK, "events": ["created", "overdue"]}, format="json"
    )
    assert r.status_code == 201
    assert WEBHOOK not in str(r.data) and r.data["webhook_url"].endswith("wxyz")
    hook = SlackChannelHook.objects.get()
    assert WEBHOOK not in hook.webhook_url_encrypted and hook.webhook_url == WEBHOOK
    listed = client_for(world["admin"]).get(hooks_url(world))
    assert WEBHOOK not in str(listed.data) and "SECRET" not in str(listed.data)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "bad",
    [
        {"webhook_url": "http://hooks.slack.com/services/T/B/x"},
        {"webhook_url": "https://evil.example.com/services/T/B/x"},
        {"webhook_url": "https://hooks.slack.com.evil.com/services/T/B/x"},
        {"events": []},
        {"events": ["nope"]},
        {"name": ""},
        {"priorities": ["huge"]},
    ],
)
def test_create_validation(world, bad):
    body = {"name": "eng", "webhook_url": WEBHOOK, "events": ["created"], **bad}
    r = client_for(world["admin"]).post(hooks_url(world), body, format="json")
    assert r.status_code == 400
    assert SlackChannelHook.objects.count() == 0


@pytest.mark.django_db
def test_permissions(world):
    hook = make_hook(world)
    body = {"name": "x", "webhook_url": WEBHOOK, "events": ["created"]}
    member = client_for(world["alice"])
    assert member.get(hooks_url(world)).status_code == 200  # members can list (masked)
    assert member.post(hooks_url(world), body, format="json").status_code == 403
    assert member.patch(hooks_url(world, hook), {"is_active": False}, format="json").status_code == 403
    assert member.delete(hooks_url(world, hook)).status_code == 403
    assert member.post(hooks_url(world, hook, "test/")).status_code == 403
    # guests and non project members cannot even see the hooks
    assert client_for(world["guest"]).get(hooks_url(world)).status_code == 404
    assert client_for(world["outsider"]).get(hooks_url(world)).status_code == 404
    assert client_for(world["outsider"]).post(hooks_url(world), body, format="json").status_code == 404
    assert SlackChannelHook.objects.count() == 1


@pytest.mark.django_db
def test_patch_and_delete(world):
    hook = make_hook(world)
    admin = client_for(world["admin"])
    r = admin.patch(hooks_url(world, hook), {"is_active": False, "events": ["commented"], "labels": ["a", "a", " b "]}, format="json")
    assert r.status_code == 200 and r.data["is_active"] is False and r.data["labels"] == ["a", "b"]
    hook.refresh_from_db()
    assert hook.webhook_url == WEBHOOK  # untouched when no new URL is sent
    assert admin.delete(hooks_url(world, hook)).status_code == 204
    assert SlackChannelHook.all_objects.count() == 0


@pytest.mark.django_db
def test_test_endpoint_sends_message(world):
    hook = make_hook(world)
    admin = client_for(world["admin"])
    with patch("plane.slackbridge.tasks.requests.post", return_value=MagicMock(status_code=200, text="ok")) as post:
        r = admin.post(hooks_url(world, hook, "test/"))
    assert r.status_code == 200 and r.data["ok"] is True
    assert "connected" in post.call_args.kwargs["json"]["text"]
    with patch("plane.slackbridge.tasks.requests.post", return_value=MagicMock(status_code=404, text="no_service")):
        r = admin.post(hooks_url(world, hook, "test/"))
    assert r.status_code == 502 and r.data["ok"] is False


@pytest.mark.django_db
def test_reminder_settings(world):
    url = "/api/slack/workspaces/team/reminder-settings/"
    assert client_for(world["alice"]).get(url).data == {"days_before": 1, "remind_at": "09:00", "also_email": False}
    assert client_for(world["alice"]).patch(url, {"days_before": 3}, format="json").status_code == 403
    admin = client_for(world["admin"])
    r = admin.patch(url, {"days_before": 3, "remind_at": "07:30", "also_email": True}, format="json")
    assert r.data == {"days_before": 3, "remind_at": "07:30", "also_email": True}
    assert admin.patch(url, {"days_before": 99}, format="json").status_code == 400
    assert admin.patch(url, {"remind_at": "soon"}, format="json").status_code == 400
    assert client_for(world["outsider"]).get("/api/slack/workspaces/nope/reminder-settings/").status_code == 404


# --------------------------------------------------------------- reminders


NOW = datetime(2026, 6, 10, 12, 0, tzinfo=pytz.UTC)


@pytest.mark.django_db
def test_due_reminders_notify_once_per_day(world, _no_celery):
    hook = make_hook(world, events=["due_soon", "overdue"])
    world["issue"].target_date = NOW.date() + timedelta(days=1)
    world["issue"].save()

    first = run_due_reminders(NOW)
    assert first == {"notifications": 1, "slack": 1}
    note = Notification.objects.get()
    assert note.receiver_id == world["alice"].id and "tomorrow" in note.title
    assert _no_celery.call_args.args[0] == str(hook.id)

    # the hourly run again the same day does nothing
    assert run_due_reminders(NOW + timedelta(hours=3)) == {"notifications": 0, "slack": 0}
    assert Notification.objects.count() == 1

    # next day the item is due today: reminded again, once
    nxt = run_due_reminders(NOW + timedelta(days=1))
    assert nxt == {"notifications": 1, "slack": 1}
    assert Notification.objects.count() == 2


@pytest.mark.django_db
def test_overdue_and_skipped_items(world, _no_celery):
    make_hook(world, events=["overdue"])  # not subscribed to due_soon
    issue = world["issue"]
    issue.target_date = NOW.date() - timedelta(days=2)
    issue.save()
    assert run_due_reminders(NOW) == {"notifications": 1, "slack": 1}
    assert "Overdue by 2 days" in Notification.objects.get().title

    # completed items, far-future items, and items overdue for too long are left alone
    Notification.objects.all().delete()
    DueReminderLog.objects.all().delete(soft=False)
    issue.state = world["done"]
    issue.save()
    assert run_due_reminders(NOW)["notifications"] == 0
    issue.state = world["todo"]
    issue.target_date = NOW.date() + timedelta(days=9)
    issue.save()
    assert run_due_reminders(NOW)["notifications"] == 0
    issue.target_date = NOW.date() - timedelta(days=60)
    issue.save()
    assert run_due_reminders(NOW)["notifications"] == 0


@pytest.mark.django_db
def test_reminder_time_of_day_uses_workspace_timezone(world):
    ws = world["ws"]
    ws.timezone = "Asia/Tokyo"  # NOW is 21:00 there
    ws.save()
    DueReminderSetting.objects.create(workspace=ws, days_before=1, remind_at=time(22, 0))
    world["issue"].target_date = NOW.date()
    world["issue"].save()
    assert run_due_reminders(NOW)["notifications"] == 0
    assert run_due_reminders(NOW + timedelta(hours=2))["notifications"] == 1


@pytest.mark.django_db
def test_reminder_window_and_email_flag(world):
    from plane.db.models import EmailNotificationLog

    DueReminderSetting.objects.create(workspace=world["ws"], days_before=3, also_email=True)
    world["issue"].target_date = NOW.date() + timedelta(days=3)
    world["issue"].save()
    assert run_due_reminders(NOW)["notifications"] == 1
    assert EmailNotificationLog.objects.filter(receiver=world["alice"]).count() == 1
    run_due_reminders(NOW + timedelta(hours=1))
    assert EmailNotificationLog.objects.count() == 1


@pytest.mark.django_db
def test_reminders_reach_watchers_and_respect_email_preferences(world):
    from plane.db.models import EmailNotificationLog, IssueSubscriber, UserNotificationPreference

    DueReminderSetting.objects.create(workspace=world["ws"], days_before=1, also_email=True)
    world["issue"].target_date = NOW.date() + timedelta(days=1)
    world["issue"].save()
    admin, guest = world["admin"], world["guest"]
    placeholder = make_user("someone@jira-import.invalid", "placeholder")
    for u in (admin, placeholder):  # watchers who are not assignees
        IssueSubscriber.objects.create(issue=world["issue"], subscriber=u, project=world["project"], workspace=world["ws"])
    # the admin switched property-change mail off: in-app yes, email no
    UserNotificationPreference.objects.create(user=admin, property_change=False)

    assert run_due_reminders(NOW)["notifications"] == 3  # alice (assignee) + admin + placeholder
    assert set(Notification.objects.values_list("receiver_id", flat=True)) == {world["alice"].id, admin.id, placeholder.id}
    mailed = set(EmailNotificationLog.objects.values_list("receiver_id", flat=True))
    assert mailed == {world["alice"].id}  # not admin (preference), not the .invalid placeholder
