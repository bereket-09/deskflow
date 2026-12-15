# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Turn GitHub / GitLab webhook payloads into links on work items. Everything in a payload is untrusted text:
it is stored as plain text with capped lengths and never rendered as HTML."""

# Python imports
import logging
import re

# Django imports
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

# Module imports
from plane.db.models import Issue, Project, State
from plane.vcs.models import (
    BRANCH,
    COMMIT,
    GITHUB,
    GITLAB,
    PR_CLOSED,
    PR_DRAFT,
    PR_MERGED,
    PR_OPEN,
    PULL_REQUEST,
    VcsLink,
)

# TAL-12, tal-12, feature/TAL-12-fix. Not inside a longer word (XTAL-12 is key XTAL-12, not TAL-12).
KEY_RE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z][A-Za-z0-9]{0,11})-(\d{1,9})(?![0-9])")
MAX_KEYS_PER_TEXT = 20
MAX_COMMITS = 100
MAX_TEXT = 255
MAX_URL = 500
MAX_BODY_SCAN = 20000


def clean(value, limit=MAX_TEXT):
    """Plain text, one line, capped. Control characters are dropped; markup is kept as inert text."""
    if not isinstance(value, str):
        return ""
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", value).strip()
    return text[:limit]


def first_line(value):
    if not isinstance(value, str):
        return ""
    return clean(value.strip().split("\n", 1)[0])


def clean_url(value):
    """Only http(s) links are kept, so a javascript: URL in a payload can never become a clickable link."""
    url = clean(value, MAX_URL)
    return url if url.lower().startswith(("http://", "https://")) else ""


def extract_keys(*texts):
    """Unique (IDENTIFIER, number) pairs found in the texts, in order of appearance."""
    found = []
    for text in texts:
        if not isinstance(text, str):
            continue
        for match in list(KEY_RE.finditer(text[:MAX_BODY_SCAN]))[:MAX_KEYS_PER_TEXT]:
            key = (match.group(1).upper(), int(match.group(2)))
            if key not in found:
                found.append(key)
    return found


def resolve_issues(workspace_id, keys):
    """Work items of this workspace for the keys; unknown projects and numbers are ignored."""
    if not keys:
        return []
    idents = {ident for ident, _ in keys}
    projects = {
        p.identifier.upper(): p.id
        for p in Project.objects.filter(workspace_id=workspace_id, identifier__in=idents, archived_at__isnull=True)
    }
    wanted = [(projects[ident], num) for ident, num in keys if ident in projects]
    if not wanted:
        return []
    by_project = {}
    for project_id, num in wanted:
        by_project.setdefault(project_id, set()).add(num)
    issues = []
    for project_id, numbers in by_project.items():
        issues.extend(Issue.issue_objects.filter(workspace_id=workspace_id, project_id=project_id, sequence_id__in=numbers))
    return issues


def _time(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = parse_datetime(value)
    except ValueError:
        return None
    if parsed is not None and timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, timezone.utc)
    return parsed


def upsert_link(connection, issue, kind, repo, ref, **fields):
    """Create or refresh the link. Returns (link, previous_state or None, created)."""
    ref, repo = clean(ref), clean(repo)
    if not ref:
        return None, None, False
    link = VcsLink.objects.filter(connection=connection, issue=issue, kind=kind, repo=repo, ref=ref).first()
    if link is None:
        link = VcsLink.objects.create(
            connection=connection, issue=issue, kind=kind, repo=repo, ref=ref,
            project_id=issue.project_id, workspace_id=issue.workspace_id, **fields,
        )
        return link, None, True
    previous = link.state
    for name, value in fields.items():
        setattr(link, name, value)
    link.save()
    return link, previous, False


# --- GitHub -------------------------------------------------------------------------------------------


def _branch_from_ref(ref):
    return ref[len("refs/heads/"):] if isinstance(ref, str) and ref.startswith("refs/heads/") else ""


def github_events(event, payload):
    """Normalise a GitHub delivery into a list of dicts {kind, repo, ref, texts, fields}."""
    repo = clean((payload.get("repository") or {}).get("full_name"))
    repo_url = clean_url((payload.get("repository") or {}).get("html_url"))
    out = []
    if event == "push":
        if payload.get("deleted"):
            return out
        branch = _branch_from_ref(payload.get("ref"))
        if branch:
            out.append({"kind": BRANCH, "repo": repo, "ref": branch, "texts": [branch],
                        "fields": {"title": clean(branch), "url": f"{repo_url}/tree/{branch}"[:MAX_URL] if repo_url else "",
                                   "author": clean((payload.get("pusher") or {}).get("name")),
                                   "occurred_at": timezone.now()}})
        for commit in (payload.get("commits") or [])[:MAX_COMMITS]:
            if not isinstance(commit, dict):
                continue
            message = commit.get("message")
            out.append({"kind": COMMIT, "repo": repo, "ref": clean(commit.get("id"), 64), "texts": [message, branch],
                        "message": message,
                        "fields": {"title": first_line(message), "author": clean((commit.get("author") or {}).get("name")),
                                   "url": clean_url(commit.get("url")), "occurred_at": _time(commit.get("timestamp")) or timezone.now()}})
    elif event == "create":
        if payload.get("ref_type") == "branch":
            branch = clean(payload.get("ref"))
            out.append({"kind": BRANCH, "repo": repo, "ref": branch, "texts": [branch],
                        "fields": {"title": branch, "url": f"{repo_url}/tree/{branch}"[:MAX_URL] if repo_url else "",
                                   "author": clean((payload.get("sender") or {}).get("login")),
                                   "occurred_at": timezone.now()}})
    elif event == "pull_request":
        pr = payload.get("pull_request") or {}
        number = pr.get("number")
        if not isinstance(number, int) or isinstance(number, bool):
            return out
        head = clean((pr.get("head") or {}).get("ref"))
        if pr.get("merged"):
            state = PR_MERGED
        elif pr.get("state") == "closed":
            state = PR_CLOSED
        elif pr.get("draft"):
            state = PR_DRAFT
        else:
            state = PR_OPEN
        texts = [pr.get("title"), pr.get("body"), head]
        out.append({"kind": PULL_REQUEST, "repo": repo, "ref": str(number), "texts": texts,
                    "fields": {"title": clean(pr.get("title")), "author": clean((pr.get("user") or {}).get("login")),
                               "state": state, "url": clean_url(pr.get("html_url")),
                               "occurred_at": _time(pr.get("updated_at")) or timezone.now()}})
        if head:
            out.append({"kind": BRANCH, "repo": repo, "ref": head, "texts": texts,
                        "fields": {"title": head, "url": f"{repo_url}/tree/{head}"[:MAX_URL] if repo_url else "",
                                   "author": clean((pr.get("user") or {}).get("login")), "occurred_at": timezone.now()}})
    return out


# --- GitLab -------------------------------------------------------------------------------------------


def gitlab_events(event, payload):
    project = payload.get("project") or {}
    repo = clean(project.get("path_with_namespace"))
    repo_url = clean_url(project.get("web_url"))
    out = []
    if event == "Push Hook":
        branch = _branch_from_ref(payload.get("ref"))
        if str(payload.get("after") or "").strip("0") == "":  # all zeros: the branch was deleted
            return out
        who = clean(payload.get("user_name"))
        if branch:
            out.append({"kind": BRANCH, "repo": repo, "ref": branch, "texts": [branch],
                        "fields": {"title": branch, "author": who, "occurred_at": timezone.now(),
                                   "url": f"{repo_url}/-/tree/{branch}"[:MAX_URL] if repo_url else ""}})
        for commit in (payload.get("commits") or [])[:MAX_COMMITS]:
            if not isinstance(commit, dict):
                continue
            message = commit.get("message")
            out.append({"kind": COMMIT, "repo": repo, "ref": clean(commit.get("id"), 64), "texts": [message, branch],
                        "message": message,
                        "fields": {"title": first_line(message), "author": clean((commit.get("author") or {}).get("name")),
                                   "url": clean_url(commit.get("url")), "occurred_at": _time(commit.get("timestamp")) or timezone.now()}})
    elif event == "Merge Request Hook":
        mr = payload.get("object_attributes") or {}
        number = mr.get("iid")
        if not isinstance(number, int) or isinstance(number, bool):
            return out
        source = clean(mr.get("source_branch"))
        mr_state = mr.get("state")
        if mr_state == "merged":
            state = PR_MERGED
        elif mr_state in ("closed", "locked"):
            state = PR_CLOSED
        elif mr.get("draft") or mr.get("work_in_progress"):
            state = PR_DRAFT
        else:
            state = PR_OPEN
        texts = [mr.get("title"), mr.get("description"), source]
        out.append({"kind": PULL_REQUEST, "repo": repo, "ref": str(number), "texts": texts,
                    "fields": {"title": clean(mr.get("title")), "author": clean((payload.get("user") or {}).get("name")),
                               "state": state, "url": clean_url(mr.get("url")),
                               "occurred_at": _time(mr.get("updated_at")) or timezone.now()}})
        if source:
            out.append({"kind": BRANCH, "repo": repo, "ref": source, "texts": texts,
                        "fields": {"title": source, "author": clean((payload.get("user") or {}).get("name")),
                                   "occurred_at": timezone.now(),
                                   "url": f"{repo_url}/-/tree/{source}"[:MAX_URL] if repo_url else ""}})
    return out


HANDLERS = {GITHUB: github_events, GITLAB: gitlab_events}
SUPPORTED = {GITHUB: ("push", "create", "pull_request", "ping"), GITLAB: ("Push Hook", "Merge Request Hook")}


# --- Applying -----------------------------------------------------------------------------------------


def first_completed_state(project_id):
    return State.objects.filter(project_id=project_id, group="completed").order_by("sequence", "created_at").first()


def move_to_done(connection, issue, number):
    """Smart action: move the item to the first completed state through the same checks automation uses
    (workflow transition rules, post functions, activity). Returns a short result text."""
    from rest_framework.exceptions import ValidationError

    from plane.workflows.approvals import config_of as approval_config_of
    from plane.workflows.services import apply_post_functions, check_transition
    from plane.workitems.activity import record_activity

    issue = Issue.objects.select_related("state").get(pk=issue.pk)
    target = first_completed_state(issue.project_id)
    if target is None:
        return "no completed state"
    if issue.state_id and issue.state.group in ("completed", "cancelled"):
        return "already closed"
    actor = connection.created_by
    try:
        transition = check_transition(issue, target.id, actor)
    except ValidationError:
        return "workflow does not allow it"
    if approval_config_of(transition):
        return "needs approval"
    old = issue.state
    issue.state = target
    issue.save()
    apply_post_functions(issue, old.id if old else None, target.id, actor)
    record_activity(
        issue, actor, "state", old.name if old else "", target.name,
        comment=f"moved by {'GitHub PR' if connection.provider == GITHUB else 'GitLab MR'} #{number} merge",
        old_identifier=old.id if old else None, new_identifier=target.id,
    )
    return "moved"


@transaction.atomic
def apply_events(connection, events):
    """Store the links for every work item key found. Returns the number of links written."""
    written = 0
    merges = []
    for ev in events:
        keys = extract_keys(*ev["texts"])
        if not keys:
            continue
        for issue in resolve_issues(connection.workspace_id, keys):
            link, previous, created = upsert_link(
                connection, issue, ev["kind"], ev["repo"], ev["ref"], **ev["fields"]
            )
            if link is None:
                continue
            written += 1
            if ev["kind"] == PULL_REQUEST and link.state == PR_MERGED and previous != PR_MERGED:
                merges.append((issue, link.ref))
    if connection.move_on_merge:
        for issue, number in merges:
            try:
                with transaction.atomic():
                    move_to_done(connection, issue, number)
            except Exception:  # a failed move must not lose the links
                logging.getLogger(__name__).exception("vcs: could not move %s", issue.pk)
    return written
