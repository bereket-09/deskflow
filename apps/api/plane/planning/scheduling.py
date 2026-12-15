# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Pure scheduling maths for finish-to-start dependencies. No database access here, so it is easy to test.

Items are {id: (start, target, done)} with datetime.date values (or None). Edges are
(predecessor, successor, lag_days). A successor must start at least lag_days + 1 day after its
predecessor's target date; moving a predecessor later pushes successors later, never earlier.
"""

from collections import defaultdict, deque
from datetime import timedelta


def _adjacency(edges):
    succs = defaultdict(list)
    for pred, succ, lag in edges:
        succs[pred].append((succ, lag))
    return succs


def would_create_cycle(edges, predecessor, successor):
    """True if adding predecessor -> successor closes a loop (successor already leads back to predecessor)."""
    if predecessor == successor:
        return True
    succs = _adjacency(edges)
    seen, stack = set(), [successor]
    while stack:
        node = stack.pop()
        if node == predecessor:
            return True
        if node in seen:
            continue
        seen.add(node)
        stack.extend(s for s, _ in succs.get(node, ()))
    return False


def cascade(items, edges, changed):
    """Push successors of the changed items forward. Returns {id: (new_start, new_target)} for moved items only."""
    succs = _adjacency(edges)
    dates = {k: (v[0], v[1]) for k, v in items.items()}
    moved = {}
    queue = deque(changed)
    budget = (len(items) + 1) * (len(items) + 1)  # a loop in bad data must not spin forever
    while queue and budget > 0:
        budget -= 1
        pred = queue.popleft()
        p_start, p_target = dates.get(pred, (None, None))
        if p_target is None:
            continue
        for succ, lag in succs.get(pred, ()):
            if succ not in items or items[succ][2]:
                continue  # unknown or finished items are not rescheduled
            s_start, s_target = dates[succ]
            if s_start is None or s_target is None:
                continue
            needed = p_target + timedelta(days=1 + lag)
            if s_start >= needed:
                continue
            shift = needed - s_start
            dates[succ] = (s_start + shift, s_target + shift)
            moved[succ] = dates[succ]
            queue.append(succ)
    return moved


def critical_path(items, edges):
    """Ids with zero slack on a dependency chain, among open items that have both dates.

    Forward dates are the planned dates; the backward pass pulls each item's latest finish from its
    successors, and items without successors may finish at the latest planned finish of any chained item.
    """
    live = {k for k, v in items.items() if v[0] and v[1] and not v[2]}
    edges = [(p, s, lag) for p, s, lag in edges if p in live and s in live]
    chained = {p for p, _, _ in edges} | {s for _, s, _ in edges}
    if not chained:
        return set()
    succs = _adjacency(edges)
    project_end = max(items[i][1] for i in chained)
    latest_finish = {}

    def lf(node, trail=()):
        if node in latest_finish:
            return latest_finish[node]
        if node in trail:
            return project_end
        limit = project_end
        for succ, lag in succs.get(node, ()):
            s_start, s_target = items[succ][0], items[succ][1]
            duration = (s_target - s_start).days
            succ_latest_start = lf(succ, trail + (node,)) - timedelta(days=duration)
            limit = min(limit, succ_latest_start - timedelta(days=1 + lag))
        latest_finish[node] = limit
        return limit

    return {i for i in chained if lf(i) <= items[i][1]}
