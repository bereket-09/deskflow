#!/usr/bin/env python3
# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
"""
Read-only export of each project's board configuration (columns, quick filters, estimation) and logo,
for `manage.py import_jira_boards`.

Every request is a GET through `jira-work raw GET` (reuses export_jira.py).

    python3 tools/jira-import/export_boards.py OUT_DIR

Reads OUT_DIR/<PROJECT>/boards.json + project.json; writes OUT_DIR/<PROJECT>/board_config.json
({"board": {...}, "configuration": {...}, "quickfilters": [...]}) and OUT_DIR/<PROJECT>/logo.png.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from export_jira import agile, download  # noqa: E402


def main():
    out_dir = sys.argv[1]
    for key in sorted(os.listdir(out_dir)):
        pdir = os.path.join(out_dir, key)
        boards_file = os.path.join(pdir, "boards.json")
        if not os.path.exists(boards_file):
            continue
        with open(boards_file) as fh:
            boards = json.load(fh)
        # The board that belongs to this project (a board can also be shared by several projects)
        mine = [b for b in boards if (b.get("location") or {}).get("projectKey") == key] or boards[:1]
        if mine:
            board = mine[0]
            result = {"board": board, "configuration": agile(f"/board/{board['id']}/configuration")}
            try:
                result["quickfilters"] = agile(f"/board/{board['id']}/quickfilter?maxResults=100").get("values", [])
            except RuntimeError:
                result["quickfilters"] = []
            with open(os.path.join(pdir, "board_config.json"), "w") as fh:
                json.dump(result, fh)
            print(f"{key}: board {board['id']}, {len(result['configuration'].get('columnConfig', {}).get('columns', []))} columns, "
                  f"{len(result['quickfilters'])} quick filters", file=sys.stderr)
        with open(os.path.join(pdir, "project.json")) as fh:
            avatar = (json.load(fh).get("avatarUrls") or {}).get("48x48", "")
        marker = "/rest/api/2"
        if marker in avatar:
            ok = download(avatar.split(marker, 1)[1], os.path.join(pdir, "logo.png"))
            print(f"{key}: logo {'saved' if ok else 'failed'}", file=sys.stderr)


if __name__ == "__main__":
    main()
