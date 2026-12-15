#!/usr/bin/env python3
# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
"""
Read-only export of Jira projects to JSON, for `manage.py import_jira`.

Every request goes through `jira-work raw GET ...` (the profile it uses refuses any
non-GET raw call), so this script cannot change anything in Jira and never sees the
API token itself.

    python3 tools/jira-import/export_jira.py OUT_DIR KEY [KEY ...] [--no-attachments] [--max-attachment-mb 25]

Output per project: OUT_DIR/KEY/{project,statuses,fields,boards,sprints,issues}.json
and OUT_DIR/KEY/attachments/<id>_<filename>.
"""

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

CLI = os.path.expanduser("~/.local/bin/jira-work")


def get(path, retries=4):
    """GET a Jira REST path (relative to /rest/api/2) and return parsed JSON."""
    for attempt in range(retries):
        proc = subprocess.run(
            [CLI, "raw", "GET", path],
            capture_output=True,
            text=True,
            env={**os.environ, "JIRA_QUIET": "1"},
        )
        if proc.returncode == 0:
            return json.loads(proc.stdout or "null")
        if "429" in proc.stdout + proc.stderr and attempt < retries - 1:
            time.sleep(2 ** attempt * 2)
            continue
        raise RuntimeError(f"GET {path} failed: {(proc.stderr or proc.stdout)[:400]}")
    return None


def download(path, out_file):
    proc = subprocess.run(
        [CLI, "raw", "GET", path, "-L", "-o", out_file],
        capture_output=True,
        text=True,
        env={**os.environ, "JIRA_QUIET": "1"},
    )
    return proc.returncode == 0


def agile(path):
    # /rest/api/2/../../agile/1.0/... — curl resolves the dot segments.
    return get("/../../agile/1.0" + path)


def paged_search(jql):
    issues, token = [], None
    while True:
        q = {
            "jql": jql,
            "maxResults": "100",
            "fields": "*all",
            "expand": "renderedFields,names",
        }
        if token:
            q["nextPageToken"] = token
        data = get("/search/jql?" + urllib.parse.urlencode(q))
        issues.extend(data.get("issues", []))
        token = data.get("nextPageToken")
        print(f"    {len(issues)} issues", file=sys.stderr, end="\r")
        if not token:
            break
    print(file=sys.stderr)
    return issues, data.get("names", {})


def all_comments(key):
    out, start = [], 0
    while True:
        data = get(f"/issue/{key}/comment?startAt={start}&maxResults=100&expand=renderedBody")
        out.extend(data.get("comments", []))
        start += len(data.get("comments", []))
        if start >= data.get("total", 0) or not data.get("comments"):
            return out


def recent_or_active(issues, days):
    """Items in an active sprint, or updated in the last `days` days (their files move now; the rest later)."""
    from datetime import datetime, timedelta, timezone

    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")

    def active(raw):
        for value in raw["fields"].values():
            if isinstance(value, list) and any(isinstance(s, dict) and s.get("state") == "active" for s in value):
                return True
        return False

    return [raw for raw in issues if (raw["fields"].get("updated") or "")[:10] >= since or active(raw)]


def download_attachments(pdir, issues, max_mb, workers=6):
    adir = os.path.join(pdir, "attachments")
    os.makedirs(adir, exist_ok=True)
    todo, skipped = [], 0
    for issue in issues:
        for att in issue["fields"].get("attachment") or []:
            if att.get("size", 0) > max_mb * 1024 * 1024:
                skipped += 1
                continue
            target = os.path.join(adir, f"{att['id']}_{att['filename'].replace('/', '_')}")
            if not os.path.exists(target):
                todo.append((att["id"], target))

    def fetch(item):
        att_id, target = item
        tmp = target + ".part"
        if download(f"/attachment/content/{att_id}", tmp):
            os.replace(tmp, target)
            return True
        return False

    with ThreadPoolExecutor(workers) as pool:
        ok = sum(pool.map(fetch, todo))
    print(f"    attachments: {ok}/{len(todo)} downloaded, {skipped} over {max_mb} MB skipped", file=sys.stderr)


def all_worklogs(key):
    out, start = [], 0
    while True:
        data = get(f"/issue/{key}/worklog?startAt={start}&maxResults=1000")
        out.extend(data.get("worklogs", []))
        start += len(data.get("worklogs", []))
        if start >= data.get("total", 0) or not data.get("worklogs"):
            return out


def watchers_of(key):
    return [w for w in get(f"/issue/{key}/watchers").get("watchers", [])]


def export_project(out_dir, key, with_attachments, max_mb):
    pdir = os.path.join(out_dir, key)
    os.makedirs(pdir, exist_ok=True)
    print(f"== {key}", file=sys.stderr)

    project = get(f"/project/{key}")
    json.dump(project, open(os.path.join(pdir, "project.json"), "w"), indent=1)
    json.dump(get(f"/project/{key}/statuses"), open(os.path.join(pdir, "statuses.json"), "w"), indent=1)

    # Boards and sprints (company-managed and team-managed scrum boards)
    boards, sprints = [], {}
    try:
        start = 0
        while True:
            page = agile(f"/board?projectKeyOrId={key}&startAt={start}&maxResults=50")
            boards.extend(page.get("values", []))
            if page.get("isLast", True):
                break
            start += 50
        for board in boards:
            if board.get("type") != "scrum":
                continue
            start = 0
            while True:
                page = agile(f"/board/{board['id']}/sprint?startAt={start}&maxResults=50")
                for s in page.get("values", []):
                    sprints[s["id"]] = s
                if page.get("isLast", True):
                    break
                start += 50
    except RuntimeError as exc:
        print(f"    boards/sprints skipped: {exc}", file=sys.stderr)
    json.dump(boards, open(os.path.join(pdir, "boards.json"), "w"), indent=1)
    json.dump(list(sprints.values()), open(os.path.join(pdir, "sprints.json"), "w"), indent=1)

    issues, names = paged_search(f'project = "{key}" ORDER BY created ASC')
    json.dump(names, open(os.path.join(pdir, "fields.json"), "w"), indent=1)

    for n, issue in enumerate(issues, 1):
        fields = issue["fields"]
        comment_field = fields.get("comment") or {}
        inline = comment_field.get("comments", [])
        if comment_field.get("total", 0) > len(inline):
            issue["_comments"] = all_comments(issue["key"])
        else:
            issue["_comments"] = inline
        if n % 25 == 0:
            print(f"    comments {n}/{len(issues)}", file=sys.stderr, end="\r")
    print(file=sys.stderr)
    json.dump(issues, open(os.path.join(pdir, "issues.json"), "w"))

    if with_attachments:
        download_attachments(pdir, issues, max_mb)

    print(f"    {len(issues)} issues, {len(sprints)} sprints, {len(boards)} boards", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out_dir")
    parser.add_argument("keys", nargs="+")
    parser.add_argument("--no-attachments", action="store_true")
    parser.add_argument("--max-attachment-mb", type=int, default=25)
    parser.add_argument("--worklogs-only", action="store_true", help="Fetch every work log into worklogs.json")
    parser.add_argument("--watchers-only", action="store_true", help="Fetch watcher lists into watchers.json")
    parser.add_argument("--comments-only", action="store_true", help="Fetch rendered comments into comments.json")
    parser.add_argument("--attachments-only", action="store_true", help="Download attachments for an existing export")
    parser.add_argument(
        "--recent-days",
        type=int,
        default=0,
        help="With --attachments-only: only items in an active sprint or updated in the last N days",
    )
    args = parser.parse_args()
    for key in args.keys:
        if args.worklogs_only:
            pdir = os.path.join(args.out_dir, key.upper())
            with open(os.path.join(pdir, "issues.json")) as fh:
                issues = json.load(fh)
            result, todo = {}, []
            for i in issues:
                wl = i["fields"].get("worklog") or {}
                if wl.get("total", 0) > len(wl.get("worklogs", [])):
                    todo.append(i["key"])
                elif wl.get("worklogs"):
                    result[i["key"]] = wl["worklogs"]
            print(f"== {key} worklogs: {len(result)} complete, {len(todo)} to fetch", file=sys.stderr)
            with ThreadPoolExecutor(4) as pool:
                result.update(dict(zip(todo, pool.map(all_worklogs, todo))))
            with open(os.path.join(pdir, "worklogs.json"), "w") as fh:
                json.dump(result, fh)
            continue
        if args.watchers_only:
            pdir = os.path.join(args.out_dir, key.upper())
            with open(os.path.join(pdir, "issues.json")) as fh:
                keys = [i["key"] for i in json.load(fh) if (i["fields"].get("watches") or {}).get("watchCount")]
            print(f"== {key} watchers for {len(keys)} issues", file=sys.stderr)
            with ThreadPoolExecutor(4) as pool:
                result = dict(zip(keys, pool.map(watchers_of, keys)))
            with open(os.path.join(pdir, "watchers.json"), "w") as fh:
                json.dump(result, fh)
            continue
        if args.comments_only:
            pdir = os.path.join(args.out_dir, key.upper())
            with open(os.path.join(pdir, "issues.json")) as fh:
                keys = [i["key"] for i in json.load(fh) if (i["fields"].get("comment") or {}).get("total")]
            print(f"== {key} comments for {len(keys)} issues", file=sys.stderr)
            with ThreadPoolExecutor(4) as pool:
                result = dict(zip(keys, pool.map(all_comments, keys)))
            with open(os.path.join(pdir, "comments.json"), "w") as fh:
                json.dump(result, fh)
            continue
        if args.attachments_only:
            pdir = os.path.join(args.out_dir, key.upper())
            print(f"== {key} attachments", file=sys.stderr)
            with open(os.path.join(pdir, "issues.json")) as fh:
                issues = json.load(fh)
            if args.recent_days:
                issues = recent_or_active(issues, args.recent_days)
                print(f"    {len(issues)} recent or active items", file=sys.stderr)
            download_attachments(pdir, issues, args.max_attachment_mb)
            continue
        export_project(args.out_dir, key.upper(), not args.no_attachments, args.max_attachment_mb)


if __name__ == "__main__":
    main()
