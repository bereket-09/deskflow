# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Unit tests for the JQL tokenizer and recursive-descent parser."""

import pytest

from plane.jql.errors import JqlError
from plane.jql.parser import BoolExpr, Clause, EmptyValue, FunctionCall, LiteralValue, NotExpr, parse_jql


def test_empty_and_order_by_only():
    q1 = parse_jql("")
    assert q1.where is None and q1.order_by == ()

    q2 = parse_jql("   order by priority desc, created asc, updated ")
    assert q2.where is None
    assert [(o.canonical_field, o.direction) for o in q2.order_by] == [
        ("priority", "DESC"),
        ("created", "ASC"),
        ("updated", "ASC"),
    ]


def test_boolean_precedence_and_parentheses():
    # AND binds tighter than OR
    q = parse_jql("project = APP OR status = Done AND priority = high")
    assert isinstance(q.where, BoolExpr) and q.where.op == "OR"
    assert isinstance(q.where.children[0], Clause) and q.where.children[0].canonical_field == "project"
    rhs = q.where.children[1]
    assert isinstance(rhs, BoolExpr) and rhs.op == "AND"
    assert [c.canonical_field for c in rhs.children] == ["status", "priority"]

    # Parentheses override precedence
    q2 = parse_jql("(project = APP OR status = Done) AND priority = high")
    assert isinstance(q2.where, BoolExpr) and q2.where.op == "AND"
    lhs = q2.where.children[0]
    assert isinstance(lhs, BoolExpr) and lhs.op == "OR"


def test_not_precedence_and_grouping():
    q = parse_jql("NOT status = Done AND priority = urgent")
    assert isinstance(q.where, BoolExpr) and q.where.op == "AND"
    assert isinstance(q.where.children[0], NotExpr)
    assert isinstance(q.where.children[0].expr, Clause)

    q2 = parse_jql("not (status = Done or status = Cancelled)")
    assert isinstance(q2.where, NotExpr)
    assert isinstance(q2.where.expr, BoolExpr) and q2.where.expr.op == "OR"


def test_operators_quoted_fields_and_functions():
    q = parse_jql(
        '"Epic Link" = APP-1 AND "Story Points" >= 5 '
        'AND assignee IN (currentUser(), membersOf("APP")) '
        'AND sprint IN openSprints() AND labels NOT IN ("wontfix", duplicate) '
        "AND resolution IS EMPTY AND due IS NOT NULL "
        'AND created >= startOfDay(-1) AND updated <= -7d '
        'AND summary ~ "foo \\"bar\\""'
    )
    assert isinstance(q.where, BoolExpr) and q.where.op == "AND"
    clauses = q.where.children
    assert clauses[0].canonical_field == "epic" and clauses[0].value == LiteralValue("APP-1", False, clauses[0].val_pos)
    assert clauses[1].canonical_field == "estimate" and clauses[1].operator == ">="
    assert clauses[2].operator == "IN" and isinstance(clauses[2].value[0], FunctionCall)
    assert clauses[2].value[1].name == "membersOf" and clauses[2].value[1].args[0].value == "APP"
    assert clauses[3].canonical_field == "sprint" and clauses[3].value[0].name == "openSprints"
    assert clauses[4].operator == "NOT IN" and len(clauses[4].value) == 2
    assert clauses[5].operator == "IS EMPTY" and clauses[5].value is None
    assert clauses[6].operator == "IS NOT EMPTY"
    assert clauses[7].value.name == "startOfDay" and clauses[7].value.args[0].value == "-1"
    assert clauses[8].value.value == "-7d"
    assert clauses[9].value.value == 'foo "bar"'


def test_empty_value_literal():
    q = parse_jql("assignee = EMPTY AND reporter != NULL")
    assert isinstance(q.where, BoolExpr)
    assert isinstance(q.where.children[0].value, EmptyValue)
    assert isinstance(q.where.children[1].value, EmptyValue)


@pytest.mark.parametrize(
    "query, expected_substr, expected_pos",
    [
        ("statu = Done", "Field 'statu' does not exist", 0),
        ("project = APP AND (status = Done", "Expecting ')' at position 32", 32),
        ("priority ~ high", "Operator '~' is not supported for field 'priority'", 9),
        ('summary ~ "unclosed', "Unterminated string literal at position 10", 10),
        ("status IN ()", "Expecting value inside 'IN (...)'", 11),
        ("ORDER BY text DESC", "cannot be used in ORDER BY", 9),
        ("status = ", "Expecting value", 9),
        ("status", "Expecting operator", 6),
        ("status ! Done", "Unexpected character '!'", 7),
    ],
)
def test_errors_include_positions(query, expected_substr, expected_pos):
    with pytest.raises(JqlError) as exc_info:
        parse_jql(query)
    assert expected_substr in exc_info.value.message
    assert exc_info.value.position == expected_pos
