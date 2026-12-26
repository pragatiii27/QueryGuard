"""Read SQL back in plain words, clause by clause.

The words come from the parsed SQL that ran, not from the model. So they describe what really
happened, even when the model's own explanation is wrong.
"""

import re

import sqlglot
from pydantic import BaseModel
from sqlglot import exp
from sqlglot.errors import SqlglotError


class SqlPart(BaseModel):
    kind: str
    words: str
    sql: str


class SafetyCheck(BaseModel):
    name: str
    detail: str


class _TooHard(Exception):
    """This expression has no short plain wording."""


_COMPARE: dict[type[exp.Expr], str] = {
    exp.EQ: "is",
    exp.NEQ: "is not",
    exp.GT: "is over",
    exp.GTE: "is at least",
    exp.LT: "is under",
    exp.LTE: "is at most",
}
_COMPARE_DATES: dict[type[exp.Expr], str] = {
    exp.GT: "is after",
    exp.GTE: "is from",
    exp.LT: "is before",
    exp.LTE: "is up to",
}
_TOTALS: dict[type[exp.Expr], str] = {
    exp.Sum: "total",
    exp.Avg: "average",
    exp.Min: "lowest",
    exp.Max: "highest",
}
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_TIME = re.compile(r"\b(date|day|week|month|quarter|year|at)\b")
# Building blocks that nobody would call a function.
_QUIET = (exp.And, exp.Or, exp.Case, exp.If, exp.Cast, exp.Exists)
_SELECT_PARTS = {
    "with_", "expressions", "distinct", "from_", "joins", "where", "group", "having", "order",
    "limit", "offset",
}  # fmt: skip


def _name(text: str) -> str:
    return text.replace("_", " ").strip()


def _list(items: list[str], last: str = "and") -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} {last} {items[-1]}"


def _say(node: exp.Expr) -> str:
    # The parser marks "not" in two ways: a Not around the node, or this flag on it.
    if node.args.get("negate"):
        if isinstance(node, exp.Is) and isinstance(node.expression, exp.Null):
            return f"{_say(node.this)} is not empty"
        raise _TooHard
    match node:
        case exp.Paren() | exp.Round() | exp.Coalesce():
            return _say(node.this)
        case exp.Cast():
            return _say(node.this)
        case exp.Column() if isinstance(node.this, exp.Identifier):
            return node.meta.get("said") or _name(node.name)
        case exp.Literal():
            if node.is_string:
                return node.name if _DATE.fullmatch(node.name) else f"“{node.name}”"
            return f"{int(node.name):,}" if node.name.isdigit() else node.name
        case exp.Boolean():
            return "yes" if node.this else "no"
        case exp.Count():
            if isinstance(node.this, exp.Distinct):
                return f"number of different {_say(node.this.expressions[0])}"
            if isinstance(node.this, (exp.Star, exp.Literal)):
                return "number of rows"
            return f"count of {_say(node.this)}"
        case exp.TimestampTrunc() | exp.DateTrunc():
            return f"{str(node.args['unit'].name).lower()} of {_say(node.this)}"
        case exp.Extract():
            return f"{node.this.name.lower()} of {_say(node.expression)}"
        case exp.And():
            return f"{_say(node.left)} and {_say(node.right)}"
        case exp.Or():
            return f"either {_say(node.left)} or {_say(node.right)}"
        case exp.In() if node.expressions:
            return f"{_say(node.this)} is {_list([_say(e) for e in node.expressions], 'or')}"
        case exp.Between():
            low, high = _say(node.args["low"]), _say(node.args["high"])
            return f"{_say(node.this)} is between {low} and {high}"
        case exp.Like() | exp.ILike() if isinstance(node.expression, exp.Literal):
            return f"{_say(node.this)} {_pattern(node.expression.name)}"
        case exp.Is() if isinstance(node.expression, exp.Null):
            return f"{_say(node.this)} is empty"
        case exp.Not():
            inner = node.this
            if isinstance(inner, exp.In) and inner.expressions:
                values = _list([_say(e) for e in inner.expressions], "or")
                return f"{_say(inner.this)} is not {values}"
            if isinstance(inner, exp.Is) and isinstance(inner.expression, exp.Null):
                return f"{_say(inner.this)} is not empty"
            if isinstance(inner, exp.Column):
                return f"{_say(inner)} is no"
    if type(node) in _TOTALS:
        return f"{_TOTALS[type(node)]} {_say(node.this)}".replace("total total", "total")
    if type(node) in _COMPARE:
        right = _say(node.expression)
        words = _COMPARE[type(node)]
        if _DATE.fullmatch(right):
            words = _COMPARE_DATES.get(type(node), words)
        return f"{_say(node.this)} {words} {right}"
    raise _TooHard


def _pattern(pattern: str) -> str:
    text = pattern.strip("%")
    if "%" in text or "_" in text:
        raise _TooHard
    starts, ends = pattern.startswith("%"), pattern.endswith("%")
    if starts and ends:
        return f"contains “{text}”"
    return f"ends with “{text}”" if starts else f"starts with “{text}”" if ends else f"is “{text}”"


def _name_owners(tree: exp.Select) -> None:
    """With several tables, plain "name" is unclear. Say "region name" instead."""
    tables = {t.alias_or_name: t.name for t in tree.find_all(exp.Table)}
    if len(tables) < 2:
        return
    for column in tree.find_all(exp.Column):
        if column.name == "name" and column.table in tables:
            owner = _name(tables[column.table])
            singular = owner[:-3] + "y" if owner.endswith("ies") else owner.removesuffix("s")
            column.meta["said"] = f"{singular} name"


def _try(node: exp.Expr, otherwise: str) -> str:
    try:
        return _say(node)
    except _TooHard:
        return otherwise


def _output(tree: exp.Select, node: exp.Expr) -> str:
    """The name of a sort or group key. `GROUP BY 1` means the first shown column."""
    if isinstance(node, exp.Literal) and not node.is_string:
        index = int(node.name) - 1
        if 0 <= index < len(tree.expressions):
            node = tree.expressions[index]
    if isinstance(node, exp.Alias):
        return _name(node.alias)
    return _try(node, "a calculated value")


def _sorting(tree: exp.Select, order: exp.Expr) -> str:
    keys = []
    for item in order.expressions:
        name = _output(tree, item.this)
        down, up = "highest first", "lowest first"
        if _TIME.search(name):
            down, up = "newest first", "oldest first"
        elif name.endswith("name"):
            down, up = "Z to A", "A to Z"
        keys.append(f"{name}, {down if item.args.get('desc') else up}")
    return " then ".join(keys)


def _sql(node: exp.Expr) -> str:
    return node.sql(dialect="postgres", pretty=True).strip()


def _limit_value(sql: str | None) -> int | None:
    try:
        tree = sqlglot.parse_one(sql or "", read="postgres")
    except SqlglotError:
        return None
    limit = tree.args.get("limit")
    if limit is None or not limit.expression.name.isdigit():
        return None
    return int(limit.expression.name)


def _limit_words(executed: int, asked: int | None) -> str:
    if asked == executed:
        return f"only the first {executed:,}" if executed > 1 else "only the first one"
    return f"at most {executed - 1:,} rows, a limit we added"


def read_sql(executed_sql: str, generated_sql: str | None) -> list[SqlPart]:
    """Split a query into clauses with plain words. An empty list means "too unusual"."""
    try:
        tree = sqlglot.parse_one(executed_sql, read="postgres")
        if (
            not isinstance(tree, exp.Select)
            or {k for k, v in tree.args.items() if v} - _SELECT_PARTS
        ):
            return []
        _name_owners(tree)
        parts = _split(tree, _limit_value(generated_sql))
        # The pieces must add up to exactly the query that ran.
        whole = "\n".join(part.sql for part in parts)
        if sqlglot.parse_one(whole, read="postgres") != tree:
            return []
    except (SqlglotError, ValueError, RecursionError):
        return []
    return parts


def _split(tree: exp.Select, asked_limit: int | None) -> list[SqlPart]:
    parts: list[SqlPart] = []

    def add(kind: str, words: str, sql: str) -> None:
        parts.append(SqlPart(kind=kind, words=words, sql=sql))

    args = tree.args
    if with_ := args.get("with_"):
        ctes = with_.expressions
        for index, cte in enumerate(ctes):
            start, end = ("WITH " if index == 0 else ""), ("," if index < len(ctes) - 1 else "")
            add("with", f"First prepare {_name(cte.alias)}", f"{start}{_sql(cte)}{end}")

    head = exp.Select(expressions=[e.copy() for e in tree.expressions])
    if distinct := args.get("distinct"):
        head.set("distinct", distinct.copy())
    shown = [
        "every column" if isinstance(e, exp.Star) or e.is_star else _output(tree, e)
        for e in tree.expressions
    ]
    more = f" and {len(shown) - 5} more columns" if len(shown) > 5 else ""
    unique = ""
    if distinct:
        on = distinct.args.get("on")
        unique = "one row per group: " if on else "each different "
    add(
        "select",
        f"Show {unique}{_list(shown[:5]) if not more else ', '.join(shown[:5]) + more}",
        _sql(head),
    )

    if from_ := args.get("from_"):
        joins = args.get("joins") or []
        sources = [from_.this, *(join.this for join in joins)]
        names = [
            _name(s.name) if isinstance(s, exp.Table) else _name(s.alias) or "a prepared list"
            for s in sources
        ]
        sql = "\n".join([_sql(from_), *(_sql(join) for join in joins)])
        add("from", f"from {_list(list(dict.fromkeys(names)))}", sql)
    if where := args.get("where"):
        add("where", f"where {_try(where.this, 'some conditions match')}", _sql(where))
    if group := args.get("group"):
        keys = [_output(tree, e) for e in group.expressions]
        is_plain = keys and not any(v for k, v in group.args.items() if k != "expressions")
        words = f"with one row per {_list(keys)}" if is_plain else "with rows put into groups"
        add("group", words, _sql(group))
    if having := args.get("having"):
        add("having", f"if {_try(having.this, 'the group fits the conditions')}", _sql(having))
    if order := args.get("order"):
        add("order", f"sorted by {_sorting(tree, order)}", _sql(order))
    if limit := args.get("limit"):
        add("limit", _limit_words(int(limit.expression.name), asked_limit), _sql(limit))
    if offset := args.get("offset"):
        add("offset", f"after skipping {_try(offset.expression, 'some')} rows", _sql(offset))
    return parts


def _function_name(node: exp.Func) -> str:
    """The name PostgreSQL uses, which can differ from the parser's."""
    written = re.match(r"(\w+)\(", node.sql(dialect="postgres"))
    return (written[1] if written else node.sql_name()).lower()


def safety_checks(
    executed_sql: str, generated_sql: str | None, tables: list[str]
) -> list[SafetyCheck]:
    """What the validator looked at, for a query that passed."""
    try:
        tree = sqlglot.parse_one(executed_sql, read="postgres")
    except SqlglotError:
        return []
    functions = sorted(
        {_function_name(n) for n in tree.find_all(exp.Func) if not isinstance(n, _QUIET)}
    )
    joins = len(list(tree.find_all(exp.Join)))
    limit = tree.args.get("limit")
    size = int(limit.expression.name) if limit else None
    asked = _limit_value(generated_sql)
    limit_text = (
        f"The query asked for {size:,}"
        if size == asked
        else f"We added one: {(size or 1) - 1:,} rows"
    )
    return [
        SafetyCheck(name="One SELECT", detail="It only reads. It cannot change data"),
        SafetyCheck(name="Known tables", detail=", ".join(tables) or "Uses no table"),
        SafetyCheck(name="Allowed functions", detail=", ".join(functions) or "Uses none"),
        SafetyCheck(name="Small enough", detail=f"{joins} {'join' if joins == 1 else 'joins'}"),
        SafetyCheck(name="Row limit", detail=limit_text),
    ]
