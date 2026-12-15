# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Jira links and people in imported HTML become mention nodes (and nothing links back to Jira)."""

import pytest
from bs4 import BeautifulSoup
from django.core.management import call_command

from plane.db.models import (
    FileAsset,
    Issue,
    IssueComment,
    Notification,
    Project,
    ProjectMember,
    State,
    User,
    Workspace,
    WorkspaceMember,
)
from plane.support.jira_links import LinkContext, convert_html
from plane.tests.conftest import django_db_setup  # noqa: F401
from plane.tests.conftest_external import mock_celery, mock_redis  # noqa: F401

SITE = "https://old.atlassian.net"


@pytest.fixture(autouse=True)
def _no_celery(mock_celery):  # noqa: F811
    yield


def placeholder(name, account):
    slug = account.lower()
    user = User.objects.create(email=f"{slug}@jira-import.invalid", username=f"jira-{slug}", display_name=name)
    first, _, last = name.partition(" ")
    user.first_name, user.last_name = first, last
    user.save()
    return user


@pytest.fixture
def world(db):
    owner = User.objects.create(email="owner@team.test", username="owner")
    ws = Workspace.objects.create(name="Team", owner=owner, slug="team")
    project = Project.objects.create(name="Customer", identifier="CTM", workspace=ws)
    State.objects.create(name="Open", group="unstarted", project=project, workspace=ws, default=True)
    issues = {n: Issue.objects.create(name=f"Item {n}", project=project, workspace=ws) for n in (1, 2)}
    dean = placeholder("Dean Morgan", "acc-dean")
    twin_a = placeholder("Pat Twin", "acc-twin-a")
    twin_b = placeholder("Pat Twin", "acc-twin-b")
    for user in (dean, twin_a, twin_b):
        WorkspaceMember.objects.create(workspace=ws, member=user, role=15)
    ProjectMember.objects.create(project=project, member=twin_b, role=15, workspace=ws)
    return {"ws": ws, "project": project, "issues": issues, "dean": dean, "twin_a": twin_a, "twin_b": twin_b}


def nodes(html):
    soup = BeautifulSoup(html, "html.parser")
    return [(m["entity_name"], m["entity_identifier"]) for m in soup.find_all("mention-component")]


def convert(world, html, **kw):
    ctx = LinkContext(world["ws"])
    return convert_html(html, ctx, world["project"].id, **kw)[0]


def test_atlassian_browse_link_becomes_issue_mention(world):
    html = f'<p>See <a href="{SITE}/browse/CTM-1">{SITE}/browse/CTM-1</a> now</p>'
    out = convert(world, html)
    assert nodes(out) == [("issue", "CTM-1")]
    assert "atlassian" not in out and "<a" not in out


def test_already_blanked_smart_link_is_recovered_from_its_text(world):
    html = f'<a href="#" title="smart-link" class="external-link">{SITE}/browse/CTM-2</a>'
    assert nodes(convert(world, html)) == [("issue", "CTM-2")]
    local = '<a href="/team/browse/CTM-2/" class="external-link">CTM-2</a>'
    assert nodes(convert(world, local)) == [("issue", "CTM-2")]


def test_unknown_key_is_plain_text_without_link(world):
    html = f'<p><a href="{SITE}/browse/ZZZ-9">{SITE}/browse/ZZZ-9</a></p>'
    out = convert(world, html)
    assert nodes(out) == []
    assert "ZZZ-9" in out and "<a" not in out and "atlassian" not in out


def test_bare_url_in_text_and_wiki_markup(world):
    out = convert(world, f"<p>Track {SITE}/browse/CTM-1 and [Done|{SITE}/browse/CTM-2] ok</p>")
    assert nodes(out) == [("issue", "CTM-1"), ("issue", "CTM-2")]
    assert "atlassian" not in out and "[Done" not in out


def test_jira_issue_macro_collapses_to_one_mention(world):
    html = (
        '<p>blocked by <span class="jira-issue-macro"><a href="/team/browse/CTM-1/" class="jira-issue-macro-key">'
        f'<img class="icon" src="{SITE}/rest/api/2/universal_avatar/x">CTM-1</a>'
        '<span class="aui-lozenge">Done</span></span> today</p>'
    )
    out = convert(world, html)
    assert nodes(out) == [("issue", "CTM-1")]
    assert "Done" not in out and "universal_avatar" not in out


def test_person_by_name_and_by_account_id(world):
    out = convert(world, '<p>Hello <a href="#" class="user-hover" rel="noopener">Dean Morgan</a> ,</p>')
    assert nodes(out) == [("user_mention", str(world["dean"].id))]
    link = f'<a href="{SITE}/secure/ViewProfile.jspa?accountId=ACC-TWIN-A">Whoever</a>'
    assert nodes(convert(world, link)) == [("user_mention", str(world["twin_a"].id))]


def test_ambiguous_name_uses_project_membership_else_plain(world):
    html = '<a href="#" class="user-hover">Pat Twin</a>'
    assert nodes(convert(world, html)) == [("user_mention", str(world["twin_b"].id))]
    ProjectMember.objects.create(project=world["project"], member=world["twin_a"], role=15, workspace=world["ws"])
    out = convert(world, html)
    assert nodes(out) == [] and "Pat Twin" in out and "<a" not in out


def test_unmapped_person_stays_as_plain_name(world):
    out = convert(world, '<p>Hi <a href="#" class="user-hover">Nobody Known</a></p>')
    assert nodes(out) == [] and "Nobody Known" in out and "<a" not in out


def test_other_jira_links_are_unlinked_attachments_point_to_our_copy(world):
    issue = world["issues"][1]
    asset = FileAsset.objects.create(
        asset="k",
        workspace=world["ws"],
        project=world["project"],
        issue=issue,
        external_source="jira",
        external_id="777",
        entity_type=FileAsset.EntityTypeContext.ISSUE_ATTACHMENT,
        is_uploaded=True,
    )
    html = (
        '<a href="/rest/api/3/attachment/content/777">sheet.xlsx'
        '<sup><img class="rendericon" src="/images/i.gif"></sup></a>'
        '<a href="/rest/api/3/attachment/content/999">gone.pcap</a>'
        f'<a href="{SITE}/wiki/spaces/X/pages/1">wiki page</a> <a href="https://example.com/x">keep</a>'
    )
    out, stats, other = convert_html(html, LinkContext(world["ws"]), world["project"].id)
    assert f"/attachments/{asset.id}/" in out and "rest/api" not in out and "atlassian" not in out
    assert "gone.pcap" in out and "wiki page" in out and 'href="https://example.com/x"' in out
    assert other["attachment (file not imported)"] == 1 and other["/wiki/spaces"] == 1


def test_conversion_is_idempotent(world):
    link = f'<a href="{SITE}/browse/CTM-1">{SITE}/browse/CTM-1</a>'
    html = f'<p>Hi <a href="#" class="user-hover">Dean Morgan</a> {link}</p>'
    once = convert(world, html)
    assert convert(world, once) == once


def test_command_rewrites_dry_run_leaves_data_and_real_run_sends_no_notifications(world, tmp_path):
    ws, project, issue = world["ws"], world["project"], world["issues"][1]
    link = f'<a href="{SITE}/browse/CTM-2">{SITE}/browse/CTM-2</a>'
    comment = IssueComment.objects.create(
        issue=issue,
        project=project,
        workspace=ws,
        actor=world["dean"],
        comment_html=f'<p><a href="#" class="user-hover">Dean Morgan</a> see {link}</p>',
        external_source="jira",
    )
    Issue.objects.filter(pk=issue.pk).update(description_html=f"<p>{link}</p>", description_binary=b"stale")
    original = IssueComment.objects.get(pk=comment.pk).comment_html

    call_command("rewrite_jira_links", workspace="team", dry_run=True)
    assert IssueComment.objects.get(pk=comment.pk).comment_html == original

    backup = tmp_path / "backup.json"
    call_command("rewrite_jira_links", workspace="team", project="ctm", backup=str(backup))
    comment.refresh_from_db()
    issue.refresh_from_db()
    assert nodes(comment.comment_html) == [("user_mention", str(world["dean"].id)), ("issue", "CTM-2")]
    assert nodes(issue.description_html) == [("issue", "CTM-2")]
    assert issue.description_binary is None  # the editor loads the new HTML, not a stale document
    assert "atlassian" not in issue.description_stripped
    assert Notification.objects.count() == 0

    call_command("rewrite_jira_links", workspace="team", restore=str(backup))
    comment.refresh_from_db()
    assert comment.comment_html == original
