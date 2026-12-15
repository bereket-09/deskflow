# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.
"""Dependency-free load generator (stdlib only) for the Plane fork.

  python3 tools/loadtest/load.py --base http://localhost:8000 --sessions loadtest_sessions.json \
      --users 200 --duration 120 --think 1.5

Each virtual user loops over the pages a person opens (issue list, issue detail, board, backlog, projects) with
a random think time, using a seeded session cookie. Prints per-endpoint p50/p95/p99, errors and requests per second.
Pass --budget-p95-ms to exit non-zero when any endpoint's p95 is above the budget.
"""

import argparse
import json
import random
import statistics
import sys
import threading
import time
import urllib.request

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://localhost:8000")
ap.add_argument("--sessions", required=True)
ap.add_argument("--users", type=int, default=5)
ap.add_argument("--duration", type=int, default=30)
ap.add_argument("--think", type=float, default=1.0)
ap.add_argument("--budget-p95-ms", type=float, default=0)
a = ap.parse_args()

cfg = json.load(open(a.sessions))
slug, pid = cfg["slug"], cfg["project_id"]
P = f"/api/workspaces/{slug}/projects/{pid}"
ENDPOINTS = {
    "projects": f"/api/workspaces/{slug}/projects/",
    "issues_list_100": f"{P}/issues/?per_page=100",
    "board": f"/api/agile{P.removeprefix('/api')}/board/",
    "backlog": f"/api/agile{P.removeprefix('/api')}/backlog/",
    "states": f"{P}/states/",
}
lock = threading.Lock()
samples = {k: [] for k in ENDPOINTS}
errors = {k: 0 for k in ENDPOINTS}
stop = time.time() + a.duration


def hit(name, cookie):
    t0 = time.perf_counter()
    ok = False
    try:
        req = urllib.request.Request(a.base + ENDPOINTS[name], headers={"Cookie": f"{cfg['cookie_name']}={cookie}"})
        with urllib.request.urlopen(req, timeout=60) as r:
            r.read()
            ok = r.status == 200
    except Exception:
        ok = False
    dt = (time.perf_counter() - t0) * 1000
    with lock:
        samples[name].append(dt)
        if not ok:
            errors[name] += 1


def user(i):
    cookie = cfg["sessions"][i % len(cfg["sessions"])]
    time.sleep(random.random() * a.think)
    while time.time() < stop:
        hit(random.choice(list(ENDPOINTS)), cookie)
        time.sleep(random.uniform(0.5, 1.5) * a.think)


threads = [threading.Thread(target=user, args=(i,), daemon=True) for i in range(a.users)]
t0 = time.time()
[t.start() for t in threads]
[t.join() for t in threads]
elapsed = time.time() - t0


def pct(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(len(v) * p / 100))] if v else 0


print(f"{a.users} users, {elapsed:.0f}s, think {a.think}s")
print(f"{'endpoint':18} {'n':>6} {'err':>4} {'p50':>7} {'p95':>7} {'p99':>7}  (ms)")
total = 0
worst = 0
for k, v in samples.items():
    total += len(v)
    p95 = pct(v, 95)
    worst = max(worst, p95)
    print(f"{k:18} {len(v):6} {errors[k]:4} {statistics.median(v) if v else 0:7.0f} {p95:7.0f} {pct(v, 99):7.0f}")
print(f"total {total} requests, {total / elapsed:.1f} req/s, errors {sum(errors.values())}")
if a.budget_p95_ms and worst > a.budget_p95_ms:
    print(f"FAIL: worst p95 {worst:.0f} ms above budget {a.budget_p95_ms:.0f} ms")
    sys.exit(1)
