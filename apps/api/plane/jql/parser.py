# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Hand-written tokenizer and recursive-descent JQL parser."""

from dataclasses import dataclass
from typing import Union

from plane.jql.errors import JqlError
from plane.jql.fields import resolve_field

RESERVED_KEYWORDS = {"AND", "OR", "NOT", "IN", "IS", "ORDER", "ASC", "DESC"}
SINGLE_CHAR_OPS = {"=", "~", ">", "<"}
TWO_CHAR_OPS = ("!=", "!~", ">=", "<=")


@dataclass(frozen=True)
class Token:
    kind: str  # WORD, STRING, OP, LPAREN, RPAREN, COMMA, EOF
    value: str
    pos: int
    end: int


def tokenize(text: str) -> list[Token]:
    """Tokenize a JQL query string, preserving character offsets for every token."""
    tokens: list[Token] = []
    n = len(text)
    i = 0

    while i < n:
        ch = text[i]
        if ch.isspace():
            i += 1
            continue

        if ch == "(":
            tokens.append(Token("LPAREN", "(", i, i + 1))
            i += 1
            continue

        if ch == ")":
            tokens.append(Token("RPAREN", ")", i, i + 1))
            i += 1
            continue

        if ch == ",":
            tokens.append(Token("COMMA", ",", i, i + 1))
            i += 1
            continue

        two = text[i : i + 2]
        if two in TWO_CHAR_OPS:
            tokens.append(Token("OP", two, i, i + 2))
            i += 2
            continue

        if ch in SINGLE_CHAR_OPS:
            tokens.append(Token("OP", ch, i, i + 1))
            i += 1
            continue

        if ch == "!":
            raise JqlError(f"Unexpected character '!' at position {i}. Use '!=' or '!~'.", i)

        if ch in ('"', "'"):
            quote = ch
            start = i
            i += 1
            chars: list[str] = []
            closed = False
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n:
                    chars.append(text[i + 1])
                    i += 2
                    continue
                if c == quote:
                    closed = True
                    i += 1
                    break
                chars.append(c)
                i += 1
            if not closed:
                raise JqlError(f"Unterminated string literal at position {start}.", start)
            tokens.append(Token("STRING", "".join(chars), start, i))
            continue

        # Unquoted word / identifier / number / relative date / key (e.g. TAL-12, -7d, 2026-12-01)
        start = i
        while i < n:
            c = text[i]
            if c.isspace() or c in ('(', ')', ',', '=', '~', '<', '>', '!', '"', "'"):
                break
            i += 1
        tokens.append(Token("WORD", text[start:i], start, i))

    tokens.append(Token("EOF", "", n, n))
    return tokens


@dataclass(frozen=True)
class LiteralValue:
    value: str
    quoted: bool
    pos: int


@dataclass(frozen=True)
class EmptyValue:
    pos: int


@dataclass(frozen=True)
class FunctionCall:
    name: str
    args: tuple[LiteralValue, ...]
    pos: int


ValueNode = Union[LiteralValue, EmptyValue, FunctionCall]


@dataclass(frozen=True)
class Clause:
    field: str
    canonical_field: str
    operator: str
    value: Union[ValueNode, tuple[ValueNode, ...], None]
    field_pos: int
    op_pos: int
    val_pos: int


@dataclass(frozen=True)
class NotExpr:
    expr: "ExprNode"
    pos: int


@dataclass(frozen=True)
class BoolExpr:
    op: str  # "AND" or "OR"
    children: tuple["ExprNode", ...]
    pos: int


ExprNode = Union[Clause, NotExpr, BoolExpr]


@dataclass(frozen=True)
class OrderByItem:
    field: str
    canonical_field: str
    direction: str  # "ASC" or "DESC"
    pos: int


@dataclass(frozen=True)
class JqlQuery:
    where: ExprNode | None
    order_by: tuple[OrderByItem, ...]


class _Parser:
    def __init__(self, tokens: list[Token], text_len: int):
        self.tokens = tokens
        self.pos = 0
        self.text_len = text_len

    def peek(self, offset: int = 0) -> Token:
        idx = self.pos + offset
        if idx >= len(self.tokens):
            return self.tokens[-1]
        return self.tokens[idx]

    def advance(self) -> Token:
        tok = self.peek()
        if self.pos < len(self.tokens) - 1:
            self.pos += 1
        return tok

    def is_kw(self, tok: Token, word: str) -> bool:
        return tok.kind == "WORD" and tok.value.upper() == word

    def is_order_by_ahead(self) -> bool:
        return self.is_kw(self.peek(0), "ORDER") and self.is_kw(self.peek(1), "BY")

    def parse(self) -> JqlQuery:
        where: ExprNode | None = None
        order_by: list[OrderByItem] = []

        if self.peek().kind != "EOF" and not self.is_order_by_ahead():
            if self.is_kw(self.peek(), "ORDER"):
                tok = self.peek()
                raise JqlError(f"Expecting 'BY' after 'ORDER' at position {tok.end}.", tok.end)
            where = self.parse_or()

        if self.is_order_by_ahead():
            self.advance()  # ORDER
            self.advance()  # BY
            order_by = self.parse_order_by()
        elif self.is_kw(self.peek(), "ORDER"):
            tok = self.peek()
            raise JqlError(f"Expecting 'BY' after 'ORDER' at position {tok.end}.", tok.end)

        if self.peek().kind != "EOF":
            tok = self.peek()
            raise JqlError(f"Unexpected '{tok.value}' at position {tok.pos}.", tok.pos)

        return JqlQuery(where=where, order_by=tuple(order_by))

    def parse_or(self) -> ExprNode:
        children = [self.parse_and()]
        first_pos = self.peek().pos
        while self.is_kw(self.peek(), "OR"):
            self.advance()
            children.append(self.parse_and())
        if len(children) == 1:
            return children[0]
        return BoolExpr("OR", tuple(children), first_pos)

    def parse_and(self) -> ExprNode:
        children = [self.parse_not()]
        first_pos = self.peek().pos
        while self.is_kw(self.peek(), "AND"):
            self.advance()
            children.append(self.parse_not())
        if len(children) == 1:
            return children[0]
        return BoolExpr("AND", tuple(children), first_pos)

    def parse_not(self) -> ExprNode:
        if self.is_kw(self.peek(), "NOT"):
            tok = self.advance()
            return NotExpr(self.parse_not(), tok.pos)
        return self.parse_primary()

    def parse_primary(self) -> ExprNode:
        tok = self.peek()
        if tok.kind == "LPAREN":
            self.advance()
            if self.peek().kind == "RPAREN":
                raise JqlError(f"Empty parentheses at position {tok.pos}.", tok.pos)
            expr = self.parse_or()
            close = self.peek()
            if close.kind != "RPAREN":
                err_pos = close.pos if close.kind != "EOF" else self.text_len
                raise JqlError(f"Expecting ')' at position {err_pos}.", err_pos)
            self.advance()
            return expr
        return self.parse_clause()

    def parse_clause(self) -> Clause:
        field_tok = self.peek()
        if field_tok.kind == "EOF":
            raise JqlError(f"Expecting field name at position {field_tok.pos}.", field_tok.pos)
        if field_tok.kind not in ("WORD", "STRING"):
            raise JqlError(f"Expecting field name at position {field_tok.pos}.", field_tok.pos)
        if field_tok.kind == "WORD" and field_tok.value.upper() in RESERVED_KEYWORDS:
            raise JqlError(
                f"Unexpected keyword '{field_tok.value}' at position {field_tok.pos}.",
                field_tok.pos,
            )

        self.advance()
        spec = resolve_field(field_tok.value)
        if spec is None:
            raise JqlError(f"Field '{field_tok.value}' does not exist.", field_tok.pos)

        op_tok = self.peek()
        if op_tok.kind == "EOF":
            raise JqlError(
                f"Expecting operator after field '{field_tok.value}' at position {op_tok.pos}.",
                op_tok.pos,
            )

        if op_tok.kind == "OP":
            self.advance()
            op = op_tok.value
            if op not in spec.operators:
                raise JqlError(
                    f"Operator '{op}' is not supported for field '{field_tok.value}'.",
                    op_tok.pos,
                )
            if self.peek().kind == "LPAREN":
                p = self.peek().pos
                raise JqlError(
                    f"Expecting single value after '{op}' (or use 'IN (...)') at position {p}.",
                    p,
                )
            val = self.parse_value()
            return Clause(
                field=field_tok.value,
                canonical_field=spec.name,
                operator=op,
                value=val,
                field_pos=field_tok.pos,
                op_pos=op_tok.pos,
                val_pos=val.pos,
            )

        if self.is_kw(op_tok, "IN"):
            self.advance()
            op = "IN"
            if op not in spec.operators:
                raise JqlError(
                    f"Operator 'IN' is not supported for field '{field_tok.value}'.",
                    op_tok.pos,
                )
            values, val_pos = self.parse_in_list(op)
            return Clause(
                field=field_tok.value,
                canonical_field=spec.name,
                operator=op,
                value=values,
                field_pos=field_tok.pos,
                op_pos=op_tok.pos,
                val_pos=val_pos,
            )

        if self.is_kw(op_tok, "NOT"):
            self.advance()
            in_tok = self.peek()
            if not self.is_kw(in_tok, "IN"):
                raise JqlError(
                    f"Expecting 'IN' after 'NOT' at position {in_tok.pos}.",
                    in_tok.pos,
                )
            self.advance()
            op = "NOT IN"
            if op not in spec.operators:
                raise JqlError(
                    f"Operator 'NOT IN' is not supported for field '{field_tok.value}'.",
                    op_tok.pos,
                )
            values, val_pos = self.parse_in_list(op)
            return Clause(
                field=field_tok.value,
                canonical_field=spec.name,
                operator=op,
                value=values,
                field_pos=field_tok.pos,
                op_pos=op_tok.pos,
                val_pos=val_pos,
            )

        if self.is_kw(op_tok, "IS"):
            self.advance()
            negated = False
            if self.is_kw(self.peek(), "NOT"):
                self.advance()
                negated = True
            target = self.peek()
            if not (self.is_kw(target, "EMPTY") or self.is_kw(target, "NULL")):
                raise JqlError(
                    f"Expecting 'EMPTY' or 'NULL' after 'IS' at position {target.pos}.",
                    target.pos,
                )
            self.advance()
            op = "IS NOT EMPTY" if negated else "IS EMPTY"
            if op not in spec.operators:
                raise JqlError(
                    f"Operator '{op}' is not supported for field '{field_tok.value}'.",
                    op_tok.pos,
                )
            return Clause(
                field=field_tok.value,
                canonical_field=spec.name,
                operator=op,
                value=None,
                field_pos=field_tok.pos,
                op_pos=op_tok.pos,
                val_pos=target.pos,
            )

        raise JqlError(
            f"Expecting operator after field '{field_tok.value}' at position {op_tok.pos}.",
            op_tok.pos,
        )

    def parse_in_list(self, op: str) -> tuple[tuple[ValueNode, ...], int]:
        tok = self.peek()
        # Allow bare function call after IN, e.g. sprint IN openSprints()
        if tok.kind == "WORD" and self.peek(1).kind == "LPAREN":
            fn = self.parse_function()
            return (fn,), fn.pos

        if tok.kind != "LPAREN":
            raise JqlError(f"Expecting '(' after '{op}' at position {tok.pos}.", tok.pos)

        open_tok = self.advance()
        if self.peek().kind == "RPAREN":
            raise JqlError(f"Expecting value inside '{op} (...)' at position {self.peek().pos}.", self.peek().pos)

        values: list[ValueNode] = [self.parse_value()]
        while self.peek().kind == "COMMA":
            self.advance()
            values.append(self.parse_value())

        close = self.peek()
        if close.kind != "RPAREN":
            err_pos = close.pos if close.kind != "EOF" else self.text_len
            raise JqlError(f"Expecting ')' at position {err_pos}.", err_pos)
        self.advance()
        return tuple(values), open_tok.pos

    def parse_value(self) -> ValueNode:
        tok = self.peek()
        if tok.kind == "EOF":
            raise JqlError(f"Expecting value at position {tok.pos}.", tok.pos)

        if tok.kind == "STRING":
            self.advance()
            return LiteralValue(tok.value, quoted=True, pos=tok.pos)

        if tok.kind == "WORD":
            if self.peek(1).kind == "LPAREN":
                return self.parse_function()
            upper = tok.value.upper()
            if upper in ("EMPTY", "NULL"):
                self.advance()
                return EmptyValue(pos=tok.pos)
            if upper in RESERVED_KEYWORDS:
                raise JqlError(f"Expecting value, got keyword '{tok.value}' at position {tok.pos}.", tok.pos)
            self.advance()
            return LiteralValue(tok.value, quoted=False, pos=tok.pos)

        raise JqlError(f"Expecting value at position {tok.pos}.", tok.pos)

    def parse_function(self) -> FunctionCall:
        name_tok = self.advance()
        self.advance()  # LPAREN
        args: list[LiteralValue] = []
        if self.peek().kind != "RPAREN":
            args.append(self.parse_fn_arg())
            while self.peek().kind == "COMMA":
                self.advance()
                args.append(self.parse_fn_arg())

        close = self.peek()
        if close.kind != "RPAREN":
            err_pos = close.pos if close.kind != "EOF" else self.text_len
            raise JqlError(f"Expecting ')' at position {err_pos}.", err_pos)
        self.advance()
        return FunctionCall(name=name_tok.value, args=tuple(args), pos=name_tok.pos)

    def parse_fn_arg(self) -> LiteralValue:
        tok = self.peek()
        if tok.kind in ("STRING", "WORD"):
            self.advance()
            return LiteralValue(tok.value, quoted=(tok.kind == "STRING"), pos=tok.pos)
        raise JqlError(f"Expecting function argument at position {tok.pos}.", tok.pos)

    def parse_order_by(self) -> list[OrderByItem]:
        items: list[OrderByItem] = []
        while True:
            field_tok = self.peek()
            if field_tok.kind not in ("WORD", "STRING"):
                raise JqlError(
                    f"Expecting field name after ORDER BY at position {field_tok.pos}.",
                    field_tok.pos,
                )
            if field_tok.kind == "WORD" and field_tok.value.upper() in RESERVED_KEYWORDS:
                raise JqlError(
                    f"Expecting field name, got '{field_tok.value}' at position {field_tok.pos}.",
                    field_tok.pos,
                )
            self.advance()
            spec = resolve_field(field_tok.value)
            if spec is None:
                raise JqlError(f"Field '{field_tok.value}' does not exist.", field_tok.pos)
            if not spec.sortable:
                raise JqlError(
                    f"Field '{field_tok.value}' cannot be used in ORDER BY.",
                    field_tok.pos,
                )

            direction = "ASC"
            if self.is_kw(self.peek(), "ASC"):
                self.advance()
                direction = "ASC"
            elif self.is_kw(self.peek(), "DESC"):
                self.advance()
                direction = "DESC"

            items.append(OrderByItem(field_tok.value, spec.name, direction, field_tok.pos))

            if self.peek().kind == "COMMA":
                self.advance()
                continue
            break
        return items


def parse_jql(text: str) -> JqlQuery:
    """Parse a JQL string into a validated AST, or raise JqlError with position."""
    raw = text or ""
    tokens = tokenize(raw)
    return _Parser(tokens, len(raw)).parse()
