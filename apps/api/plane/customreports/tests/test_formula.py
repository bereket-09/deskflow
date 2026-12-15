# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import datetime

import pytest

from plane.customreports import formula as fm

UTC = datetime.timezone.utc
ROW = {
    "estimate": 5.0, "priority": "urgent", "name": "Fix it", "due_date": datetime.date(2026, 12, 10),
    "created_at": datetime.datetime(2026, 12, 1, tzinfo=UTC), "customer_impact": 3.0, "empty": None,
}
CTX = {"row": ROW, "children": [{"estimate": 2.0}, {"estimate": 3.0}, {"estimate": None}]}


def calc(text):
    return fm.compute(text, CTX, now=datetime.datetime(2026, 12, 5, tzinfo=UTC))


@pytest.mark.parametrize(
    "text,expected",
    [
        ("1 + 2 * 3", 7.0),
        ("(1 + 2) * 3", 9.0),
        ("estimate * 2 - 1", 9.0),
        ("-estimate", -5.0),
        ("10 % 4", 2.0),
        ("{Customer impact} * estimate", 15.0),
        ('IF(priority = "urgent", 3, 1)', 3.0),
        ('IF(priority = "low", 3, 1)', 1.0),
        ("IF(estimate > 8, 1)", None),
        ('IF(AND(estimate >= 5, NOT(priority = "low")), "yes", "no")', "yes"),
        ("SUM(children.estimate)", 5.0),
        ("AVG(children.estimate)", 2.5),
        ("MAX(children.estimate)", 3.0),
        ("COUNT(children)", 3.0),
        ("SUM(children.estimate) / estimate", 1.0),
        ("DATEDIFF(due_date, created_at)", 9.0),
        ('DATEDIFF(due_date, created_at, "hours")', 216.0),
        ("DATEDIFF(TODAY(), created_at)", 4.0),
        ("empty + 1", None),
        ("COALESCE(empty, 7)", 7.0),
        ("ISBLANK(empty)", True),
        ('CONCAT(name, " #", estimate)', "Fix it #5"),
        ("ROUND(10 / 3, 1)", 3.3),
        ("estimate <> 5", False),
    ],
)
def test_formulas(text, expected):
    value, error = calc(text)
    assert error is None, error
    assert value == expected


@pytest.mark.parametrize(
    "text,fragment",
    [
        ("1 +", "ends too early"),
        ("nope + 1", "Unknown field"),
        ("1 / 0", "Division by zero"),
        ("FOO(1)", "Unknown function"),
        ("IF(1)", "argument"),
        ("__import__('os')", "Unknown"),
        ("1 $ 2", "Unexpected"),
        ("((((((((((((((((((((((((((((((((1))))))))))))))))))))))))))))))))", "deeply"),
        ("name + 1", "not a number"),
    ],
)
def test_formula_errors_do_not_raise(text, fragment):
    value, error = calc(text)
    assert value is None and fragment in error
