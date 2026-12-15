# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""A small, safe formula language for computed table columns. Nothing is eval()ed.

    estimate * 2                      arithmetic: + - * / % and parentheses
    IF(priority = "urgent", 3, 1)     comparisons: = == != <> < <= > >=, AND(), OR(), NOT()
    DATEDIFF(due_date, created_at)    DATEDIFF(end, start [, "days" | "hours" | "weeks"])
    SUM(children.estimate)            SUM / AVG / MIN / MAX / COUNT over sub-items (or over plain numbers)
    {Customer impact} * 2             braces for names with spaces (custom fields)
Also ROUND, ABS, TODAY, NOW, CONCAT, LEN, ISBLANK, COALESCE. Blank values make arithmetic blank."""

import datetime
import re

MAX_LENGTH = 500
MAX_DEPTH = 30


class FormulaError(Exception):
    pass


TOKEN = re.compile(
    r"""\s*(?:
      (?P<num>\d+(?:\.\d+)?)
     |(?P<str>"[^"]*"|'[^']*')
     |(?P<brace>\{[^}]+\})
     |(?P<name>[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*|\.\{[^}]+\})?)
     |(?P<op><>|==|!=|<=|>=|[-+*/%()<>=,])
    )""",
    re.X,
)


def tokenize(text):
    if len(text) > MAX_LENGTH:
        raise FormulaError(f"At most {MAX_LENGTH} characters.")
    pos, out = 0, []
    while pos < len(text):
        if not text[pos:].strip():
            break
        m = TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise FormulaError(f"Unexpected character near '{text[pos:pos + 10].strip()}'.")
        kind = m.lastgroup
        out.append((kind, m.group(kind)))
        pos = m.end()
    return out


class Parser:
    def __init__(self, text):
        self.toks = tokenize(text)
        self.i = 0
        self.depth = 0

    def peek(self):
        return self.toks[self.i] if self.i < len(self.toks) else (None, None)

    def take(self):
        tok = self.peek()
        self.i += 1
        return tok

    def expect(self, value):
        if self.take()[1] != value:
            raise FormulaError(f"Expected '{value}'.")

    def parse(self):
        if not self.toks:
            raise FormulaError("The formula is empty.")
        node = self.comparison()
        if self.i != len(self.toks):
            raise FormulaError(f"Unexpected '{self.peek()[1]}'.")
        return node

    def comparison(self):
        left = self.sum()
        while self.peek()[0] == "op" and self.peek()[1] in ("=", "==", "!=", "<>", "<", "<=", ">", ">="):
            op = self.take()[1]
            left = ("cmp", op, left, self.sum())
        return left

    def sum(self):
        left = self.product()
        while self.peek()[0] == "op" and self.peek()[1] in ("+", "-"):
            op = self.take()[1]
            left = ("bin", op, left, self.product())
        return left

    def product(self):
        left = self.unary()
        while self.peek()[0] == "op" and self.peek()[1] in ("*", "/", "%"):
            op = self.take()[1]
            left = ("bin", op, left, self.unary())
        return left

    def unary(self):
        if self.peek() == ("op", "-"):
            self.take()
            return ("neg", self.unary())
        return self.atom()

    def atom(self):
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise FormulaError("Formula is nested too deeply.")
        kind, value = self.take()
        try:
            if kind == "num":
                return ("lit", float(value))
            if kind == "str":
                return ("lit", value[1:-1])
            if kind == "brace":
                return ("ref", value[1:-1])
            if kind == "name":
                if self.peek() == ("op", "("):
                    self.take()
                    args = []
                    if self.peek() != ("op", ")"):
                        args.append(self.comparison())
                        while self.peek() == ("op", ","):
                            self.take()
                            args.append(self.comparison())
                    self.expect(")")
                    return ("call", value.upper(), args)
                return ("ref", value)
            if (kind, value) == ("op", "("):
                node = self.comparison()
                self.expect(")")
                return node
            raise FormulaError("The formula ends too early." if kind is None else f"Unexpected '{value}'.")
        finally:
            self.depth -= 1


def parse(text):
    return Parser(str(text or "")).parse()


def norm(name):
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")


def _num(v):
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(v)
    except (TypeError, ValueError):
        raise FormulaError(f"'{v}' is not a number.")


def _date(v):
    if v is None or v == "":
        return None
    if isinstance(v, datetime.datetime):
        return v
    if isinstance(v, datetime.date):
        return datetime.datetime(v.year, v.month, v.day, tzinfo=datetime.timezone.utc)
    try:
        d = datetime.datetime.fromisoformat(str(v))
    except ValueError:
        raise FormulaError(f"'{v}' is not a date.")
    return d if d.tzinfo else d.replace(tzinfo=datetime.timezone.utc)


def _flat(args):
    out = []
    for a in args:
        out.extend(a if isinstance(a, list) else [a])
    return [n for n in (_num(x) for x in out) if n is not None]


def _lookup(ctx, name):
    """ctx: {"row": {norm_name: value}, "children": [row, ...]}. children.<field> gives a list."""
    if name.lower().startswith("children."):
        key = norm(name.split(".", 1)[1].strip("{}"))
        return [c.get(key) for c in ctx.get("children") or []]
    if name.lower() in ("children", "subitems"):
        return [1] * len(ctx.get("children") or [])
    key = norm(name.strip("{}"))
    row = ctx["row"]
    if key not in row:
        raise FormulaError(f"Unknown field '{name}'.")
    return row[key]


def evaluate(node, ctx, now=None):
    now = now or datetime.datetime.now(datetime.timezone.utc)
    t = node[0]
    if t == "lit":
        return node[1]
    if t == "ref":
        return _lookup(ctx, node[1])
    if t == "neg":
        v = _num(evaluate(node[1], ctx, now))
        return None if v is None else -v
    if t == "bin":
        a, b = _num(evaluate(node[2], ctx, now)), _num(evaluate(node[3], ctx, now))
        if a is None or b is None:
            return None
        op = node[1]
        if op == "+":
            return a + b
        if op == "-":
            return a - b
        if op == "*":
            return a * b
        if b == 0:
            raise FormulaError("Division by zero.")
        return a / b if op == "/" else a % b
    if t == "cmp":
        a, b = evaluate(node[2], ctx, now), evaluate(node[3], ctx, now)
        op = node[1]
        if op in ("=", "==", "!=", "<>"):
            eq = _same(a, b)
            return eq if op in ("=", "==") else not eq
        if a is None or b is None:
            return False
        try:
            a, b = (_num(a), _num(b)) if _numeric(a) and _numeric(b) else (_cmp_val(a), _cmp_val(b))
            return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]
        except TypeError:
            raise FormulaError("Cannot compare those values.")
    return _call(node[1], node[2], ctx, now)


def _numeric(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _cmp_val(v):
    if isinstance(v, (datetime.date, datetime.datetime)):
        return _date(v)
    return str(v)


def _same(a, b):
    if a in (None, "") and b in (None, ""):
        return True
    if _numeric(a) and _numeric(b):
        return float(a) == float(b)
    return str(a).lower() == str(b).lower()


def _arity(name, args, low, high=None):
    high = low if high is None else high
    if not low <= len(args) <= high:
        raise FormulaError(f"{name} takes {low if low == high else f'{low} to {high}'} argument(s).")


def _call(name, args, ctx, now):
    def ev(i):
        return evaluate(args[i], ctx, now)

    if name == "IF":
        _arity(name, args, 2, 3)
        cond = ev(0)
        if cond:
            return ev(1)
        return ev(2) if len(args) == 3 else None
    if name == "AND":
        return all(bool(evaluate(a, ctx, now)) for a in args)
    if name == "OR":
        return any(bool(evaluate(a, ctx, now)) for a in args)
    if name == "NOT":
        _arity(name, args, 1)
        return not ev(0)
    if name == "ISBLANK":
        _arity(name, args, 1)
        v = ev(0)
        return v is None or v == "" or v == []
    if name == "COALESCE":
        for a in args:
            v = evaluate(a, ctx, now)
            if v not in (None, ""):
                return v
        return None
    if name in ("SUM", "AVG", "MIN", "MAX", "COUNT"):
        _arity(name, args, 1, 20)
        values = _flat([evaluate(a, ctx, now) for a in args])
        if name == "COUNT":
            return float(len(values))
        if not values:
            return 0.0 if name == "SUM" else None
        return {"SUM": sum(values), "AVG": sum(values) / len(values), "MIN": min(values), "MAX": max(values)}[name]
    if name == "ROUND":
        _arity(name, args, 1, 2)
        v = _num(ev(0))
        return None if v is None else round(v, int(_num(ev(1)) or 0) if len(args) == 2 else 0)
    if name == "ABS":
        _arity(name, args, 1)
        v = _num(ev(0))
        return None if v is None else abs(v)
    if name == "TODAY":
        _arity(name, args, 0)
        return now.date()
    if name == "NOW":
        _arity(name, args, 0)
        return now
    if name == "CONCAT":
        return "".join("" if (v := evaluate(a, ctx, now)) is None else _text(v) for a in args)
    if name == "LEN":
        _arity(name, args, 1)
        return float(len(_text(ev(0))))
    if name == "DATEDIFF":
        _arity(name, args, 2, 3)
        end, start = _date(ev(0)), _date(ev(1))
        if end is None or start is None:
            return None
        unit = str(ev(2) if len(args) == 3 else "days").lower()
        seconds = (end - start).total_seconds()
        divisor = {"days": 86400, "day": 86400, "hours": 3600, "hour": 3600, "weeks": 604800, "week": 604800, "minutes": 60}.get(unit)
        if divisor is None:
            raise FormulaError("DATEDIFF unit must be days, hours or weeks.")
        return round(seconds / divisor, 2)
    raise FormulaError(f"Unknown function {name}.")


def _text(v):
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def compute(formula, ctx, now=None):
    """Return (value, error). Dates come back as ISO strings; numbers are rounded to 4 places."""
    try:
        value = evaluate(parse(formula), ctx, now)
    except FormulaError as exc:
        return None, str(exc)
    except (OverflowError, RecursionError):
        return None, "The formula is too large to evaluate."
    if isinstance(value, float):
        value = round(value, 4)
    elif isinstance(value, (datetime.date, datetime.datetime)):
        value = value.isoformat()
    elif isinstance(value, list):
        value = None
    return value, None


def validate(formula):
    """Raise FormulaError for syntax errors and unknown functions."""
    node = parse(formula)

    def walk(n):
        if n[0] == "call":
            if n[1] not in FUNCTIONS:
                raise FormulaError(f"Unknown function {n[1]}.")
            for a in n[2]:
                walk(a)
        elif n[0] in ("bin", "cmp"):
            walk(n[2])
            walk(n[3])
        elif n[0] == "neg":
            walk(n[1])

    walk(node)


FUNCTIONS = {"IF", "AND", "OR", "NOT", "ISBLANK", "COALESCE", "SUM", "AVG", "MIN", "MAX", "COUNT", "ROUND", "ABS",
             "TODAY", "NOW", "CONCAT", "LEN", "DATEDIFF"}
