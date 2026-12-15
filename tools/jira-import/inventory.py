#!/usr/bin/env python3
# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
"""List every Jira field with data in an export: python3 inventory.py EXPORT_DIR OUT.json"""
import json, os, sys, collections
root = sys.argv[1]
keys = ["SUP", "DEVOPS", "CTM", "TAL"]
names = {}
used = collections.defaultdict(lambda: collections.Counter())
types = collections.defaultdict(lambda: collections.Counter())
samples = {}
statuses = collections.defaultdict(set)
itypes = collections.defaultdict(collections.Counter)
for k in keys:
    d = os.path.join(root, k)
    names.update(json.load(open(f"{d}/fields.json")))
    for i in json.load(open(f"{d}/issues.json")):
        f = i["fields"]
        itypes[k][f["issuetype"]["name"]] += 1
        statuses[k].add((f["status"]["name"], f["status"]["statusCategory"]["key"]))
        for fid, v in f.items():
            if v in (None, [], {}, "") or (isinstance(v, dict) and v.get("total") == 0 and "comments" in v or (isinstance(v,dict) and v.get("total")==0 and "worklogs" in v)):
                continue
            used[fid][k] += 1
            t = type(v).__name__
            if isinstance(v, dict): t = "object:" + ",".join(sorted(v)[:4])
            if isinstance(v, list) and v and isinstance(v[0], dict): t = "list[object:" + ",".join(sorted(v[0])[:4]) + "]"
            types[fid][t] += 1
            if fid not in samples:
                s = v
                if isinstance(v, dict): s = v.get("value") or v.get("name") or v.get("displayName") or v.get("key") or str(v)[:60]
                if isinstance(v, list): s = [ (x.get("value") or x.get("name") or x.get("displayName") or str(x)[:40]) if isinstance(x, dict) else x for x in v[:3]]
                samples[fid] = str(s)[:70]
out = {"fields": [], "issue_types": {k: dict(v) for k, v in itypes.items()}, "statuses": {k: sorted(v) for k, v in statuses.items()}}
for fid in sorted(used, key=lambda x: -sum(used[x].values())):
    out["fields"].append({"id": fid, "name": names.get(fid, fid), "counts": dict(used[fid]), "type": types[fid].most_common(1)[0][0], "sample": samples.get(fid, "")})
json.dump(out, open(sys.argv[2], "w"), indent=1)
print(len(out["fields"]), "fields with data")
for x in out["fields"]: print(f'{x["name"][:34]:34} {x["id"][:18]:18} {sum(x["counts"].values()):5}  {x["type"][:30]:30} {x["sample"][:50]}')
print(json.dumps(out["issue_types"]))
for k,v in out["statuses"].items(): print(k, v)
