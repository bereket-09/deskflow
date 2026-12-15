# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from datetime import date

import pytest

from plane.planning import scheduling as s

D = date.fromisoformat


def items(**kw):
    return {k: (D(v[0]), D(v[1]), v[2] if len(v) > 2 else False) for k, v in kw.items()}


def test_cascade_pushes_successors_and_keeps_duration():
    its = items(a=("2026-01-05", "2026-01-12"), b=("2026-01-10", "2026-01-16"), c=("2026-01-17", "2026-01-18"))
    moved = s.cascade(its, [("a", "b", 0), ("b", "c", 0)], ["a"])
    assert moved["b"] == (D("2026-01-13"), D("2026-01-19"))
    assert moved["c"] == (D("2026-01-20"), D("2026-01-21"))


def test_cascade_respects_lag_and_never_pulls_earlier():
    its = items(a=("2026-01-05", "2026-01-09"), b=("2026-01-20", "2026-01-22"))
    assert s.cascade(its, [("a", "b", 0)], ["a"]) == {}
    assert s.cascade(its, [("a", "b", 14)], ["a"])["b"][0] == D("2026-01-24")


def test_cascade_skips_done_and_undated_and_survives_loops():
    its = items(a=("2026-01-05", "2026-01-12"), b=("2026-01-06", "2026-01-07", True))
    assert s.cascade(its, [("a", "b", 0)], ["a"]) == {}
    its = items(a=("2026-01-05", "2026-01-12"), b=("2026-01-06", "2026-01-07"))
    s.cascade(its, [("a", "b", 0), ("b", "a", 0)], ["a"])  # terminates


def test_cycle_detection():
    edges = [("a", "b", 0), ("b", "c", 0)]
    assert s.would_create_cycle(edges, "c", "a")
    assert s.would_create_cycle(edges, "a", "a")
    assert not s.would_create_cycle(edges, "a", "c")


def test_critical_path_is_the_chain_that_sets_the_end_date():
    its = items(
        a=("2026-01-05", "2026-01-09"),
        b=("2026-01-10", "2026-01-16"),
        c=("2026-01-17", "2026-01-18"),
        x=("2026-01-05", "2026-01-06"),
        y=("2026-01-07", "2026-01-08"),
    )
    edges = [("a", "b", 0), ("b", "c", 0), ("x", "y", 0)]
    assert s.critical_path(its, edges) == {"a", "b", "c"}
    assert s.critical_path(its, []) == set()
