# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Who appears on which Jira board, and how. Input for `manage.py classify_people`.

Usage: python3 -I people_evidence.py <export dir> <out.json> [--internal SUP,DEVOPS]
Reads each board's issues, comments and worklogs one file at a time (the TAL export is large) and writes, per
Jira account id: names, e-mails, Jira account type and, per board, how many times the person was reporter,
creator, assignee, commenter or work log author. Read-only; nothing is sent anywhere.
"""

import collections
import json
import sys
from pathlib import Path

ROLES = ("reporter", "creator", "assignee")


def main(export, out):
    people = {}

    def see(user, board, role):
        if not isinstance(user, dict) or not user.get("accountId"):
            return
        p = people.setdefault(user["accountId"], {"names": set(), "emails": set(), "types": set(), "boards": {}})
        if user.get("displayName"):
            p["names"].add(user["displayName"])
        if user.get("emailAddress"):
            p["emails"].add(user["emailAddress"])
        if user.get("accountType"):
            p["types"].add(user["accountType"])
        p["boards"].setdefault(board, collections.Counter())[role] += 1

    def comments_of(blob):
        for v in blob.values() if isinstance(blob, dict) else blob:
            yield from v if isinstance(v, list) else (v.get("comments", []) if isinstance(v, dict) else [])

    for board_dir in sorted(Path(export).iterdir()):
        if not (board_dir / "issues.json").exists():
            continue
        board = board_dir.name
        issues = json.load(open(board_dir / "issues.json"))
        for issue in issues:
            f = issue.get("fields", {})
            for role in ROLES:
                see(f.get(role), board, role)
            for w in (f.get("worklog") or {}).get("worklogs", []):
                see(w.get("author"), board, "worklog")
            for c in (f.get("comment") or {}).get("comments", []):
                see(c.get("author"), board, "comment")
        del issues
        for name, role in (("comments.json", "comment"), ("worklogs.json", "worklog")):
            path = board_dir / name
            if not path.exists():
                continue
            blob = json.load(open(path))
            rows = comments_of(blob) if role == "comment" else (
                w for v in (blob.values() if isinstance(blob, dict) else blob)
                for w in (v if isinstance(v, list) else v.get("worklogs", []) if isinstance(v, dict) else [])
            )
            for row in rows:
                if isinstance(row, dict):
                    see(row.get("author"), board, role)
            del blob
    data = {
        a: {
            "names": sorted(p["names"]),
            "emails": sorted(p["emails"]),
            "types": sorted(p["types"]),
            "boards": {b: dict(c) for b, c in p["boards"].items()},
        }
        for a, p in people.items()
    }
    Path(out).write_text(json.dumps(data, indent=1, sort_keys=True))
    print(f"{len(data)} people written to {out}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
