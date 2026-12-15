#!/usr/bin/env python3
# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
"""
Read-only export of Jira change history, for `manage.py import_jira_history`.

Reuses `get` from export_jira.py, so every request is a GET through `jira-work raw GET`.

    python3 tools/jira-import/export_changelogs.py OUT_DIR --keys-file keys.txt

Writes OUT_DIR/<PROJECT>/changelogs.json = {"CTM-9": [history, ...]} (oldest first), only for the
keys listed in --keys-file (one per line; default: every issue in OUT_DIR/<PROJECT>/issues.json).
"""

import argparse
import json
import os
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from export_jira import get  # noqa: E402


def all_histories(key):
    out, start = [], 0
    while True:
        page = get(f"/issue/{key}/changelog?startAt={start}&maxResults=100")
        values = page.get("values", [])
        out.extend(values)
        start += len(values)
        if not values or page.get("isLast") or start >= page.get("total", start):
            break
    return sorted(out, key=lambda h: h.get("created", ""))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out_dir")
    parser.add_argument("--keys-file", default="")
    args = parser.parse_args()
    wanted = None
    if args.keys_file:
        with open(args.keys_file) as fh:
            wanted = {line.strip().upper() for line in fh if line.strip()}
    by_project = defaultdict(list)
    for name in sorted(os.listdir(args.out_dir)):
        path = os.path.join(args.out_dir, name, "issues.json")
        if not os.path.exists(path):
            continue
        with open(path) as fh:
            for issue in json.load(fh):
                if wanted is None or issue["key"] in wanted:
                    by_project[name].append(issue["key"])
    for project, keys in by_project.items():
        print(f"== {project}: {len(keys)} changelogs", file=sys.stderr)
        with ThreadPoolExecutor(4) as pool:
            result = dict(zip(keys, pool.map(all_histories, keys)))
        with open(os.path.join(args.out_dir, project, "changelogs.json"), "w") as fh:
            json.dump(result, fh)


if __name__ == "__main__":
    main()
