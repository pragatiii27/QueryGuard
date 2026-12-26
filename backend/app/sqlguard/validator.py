"""Check SQL before it goes near a database.

The input is treated as hostile, whoever wrote it. This module is a pure function: no
network, no database, no model. It is the second wall. The first is the database role.
"""

import logging
from dataclasses import dataclass
from typing import Any

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.normalize_identifiers import normalize_identifiers
from sqlglot.optimizer.qualify import qualify
from sqlglot.schema import MappingSchema

from app.schema.document import SchemaDocument
from app.sqlguard import rules

# The parser logs the SQL it cannot read. That could put user data in our logs.
logging.getLogger("sqlglot").setLevel(logging.CRITICAL)

MAX_LENGTH = 10_000
MAX_NODES = 1_500
MAX_JOINS = 12
MAX_CTES = 10
MAX_DEPTH = 6
MAX_SET_OPERATIONS = 6
# Joining text to itself again and again can grow without limit.
MAX_CONCATENATIONS = 8


class SqlRejected(Exception):
    """Why a statement was refused, in words that are safe to show.

    `is_mistake` separates an honest slip, such as a wrong column name, from something the
    model should never write. Only a slip is worth a second try.
    """

    def __init__(self, code: str, message: str, is_mistake: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.is_mistake = is_mistake


@dataclass(frozen=True)
class ValidatedQuery:
    """SQL that passed every check. Only `validate` should create one."""

    sql: str
    tables: tuple[str, ...]
    row_limit: int


def validate(sql: str, document: SchemaDocument, row_limit: int) -> ValidatedQuery:
    """Return safe SQL with a row limit, or raise SqlRejected.

    The result asks for one row more than `row_limit`. If that row comes back, we know that
    the result was cut off.
    """
    tree = _parse(sql)
    tables = _check(tree, document)
    _limit_rows(tree, row_limit)

    # What we return is written from the checked tree, never copied from the input. Reading
    # it once more proves that the writer did not produce something we would refuse.
    final = tree.sql(dialect="postgres", comments=False)
    _check(_parse(final), document)
    return ValidatedQuery(sql=final, tables=tuple(sorted(tables)), row_limit=row_limit)


def _parse(sql: str) -> exp.Query:
    if len(sql) > MAX_LENGTH or "\0" in sql:
        raise SqlRejected("too_complex", "The query is too long.")
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except (SqlglotError, RecursionError, ValueError):
        raise SqlRejected("invalid_sql", "This is not valid SQL.", is_mistake=True) from None
    if not statements:
        raise SqlRejected("invalid_sql", "There is no SQL here.", is_mistake=True)
    if len(statements) > 1:
        raise SqlRejected("multiple_statements", "Only one statement is allowed.")
    tree = statements[0]
    if not isinstance(tree, exp.Select | exp.SetOperation):
        name = rules.WRITE_NAMES.get(type(tree).__name__)
        what = f"{name} is not allowed. " if name else ""
        raise SqlRejected("not_a_select", f"{what}Only SELECT queries can run.")
    return tree


def _check(tree: exp.Query, document: SchemaDocument) -> set[str]:
    nodes = list(tree.walk())
    _check_size(tree, nodes)
    for node in nodes:
        _check_node(node)
    normalize_identifiers(tree, dialect="postgres")
    tables = _check_tables(tree, document)
    _check_columns(tree, document)
    return tables


def _check_size(tree: exp.Query, nodes: list[exp.Expr]) -> None:
    def count(kind: type[exp.Expr] | tuple[type[exp.Expr], ...]) -> int:
        return sum(isinstance(node, kind) for node in nodes)

    depth = max(
        sum(isinstance(parent, exp.Select) for parent in _parents(node))
        for node in nodes
        if isinstance(node, exp.Select)
    )
    concatenations = count((exp.DPipe, exp.Concat, exp.ConcatWs))
    if (
        len(nodes) > MAX_NODES
        or count(exp.Join) > MAX_JOINS
        or count(exp.CTE) > MAX_CTES
        or count(exp.SetOperation) > MAX_SET_OPERATIONS
        or concatenations > MAX_CONCATENATIONS
        or depth > MAX_DEPTH
    ):
        raise SqlRejected("too_complex", "The query is too complex. Try a simpler question.")


def _parents(node: exp.Expr) -> list[exp.Expr]:
    found = []
    parent = node.parent
    while parent is not None:
        found.append(parent)
        parent = parent.parent
    return found


def _check_node(node: exp.Expr) -> None:
    name = type(node).__name__
    if name in rules.WRITE_NAMES:
        raise SqlRejected("not_a_select", f"{rules.WRITE_NAMES[name]} is not allowed.")
    if isinstance(node, exp.Anonymous):
        if node.name.lower() not in rules.SAFE_UNKNOWN_FUNCTIONS:
            raise _unsafe_function(node.name)
    elif isinstance(node, exp.Func) and name not in rules.SAFE_FUNCTIONS:
        raise _unsafe_function(node.sql_name())
    elif not isinstance(node, exp.Func) and name not in rules.SAFE_NODES:
        raise SqlRejected("unsupported_sql", "The query uses a feature that is not allowed.")

    for kind, allowed in rules.SAFE_OPTIONS.items():
        if isinstance(node, kind):
            extra = {option for option, value in node.args.items() if value} - allowed
            if extra & {"into", "locks"}:
                raise SqlRejected("not_a_select", "Only plain SELECT queries can run.")
            if extra:
                raise SqlRejected(
                    "unsupported_sql", "The query uses a feature that is not allowed."
                )
    if isinstance(node, exp.DataType) and node.this not in rules.SAFE_TYPES:
        raise SqlRejected("unsupported_sql", "The query converts to a type that is not allowed.")
    # A function in FROM is wrapped in a Table node whose name is not a plain identifier.
    if isinstance(node, exp.Table) and not isinstance(node.this, exp.Identifier):
        raise SqlRejected("unsupported_sql", "Only tables can be used in FROM.")
    if isinstance(node, exp.Limit | exp.Offset):
        value = node.expression
        if not isinstance(value, exp.Literal) or value.is_string or not value.name.isdigit():
            raise SqlRejected("unsupported_sql", "LIMIT and OFFSET must be plain numbers.")


def _unsafe_function(name: str) -> SqlRejected:
    shown = "".join(c for c in name.lower() if c.isalnum() or c == "_")[:63]
    return SqlRejected("unsafe_function", f"The function {shown} is not allowed.")


def _check_tables(tree: exp.Query, document: SchemaDocument) -> set[str]:
    by_name: dict[str, list[str]] = {}
    for table in document.tables:
        by_name.setdefault(table.name, []).append(table.schema_name)

    ctes = {cte.alias for cte in tree.find_all(exp.CTE)}
    for name in ctes:
        # If a CTE shares a name with a real table, it is unclear which one a query reads.
        # PostgreSQL's own tables all start with pg_.
        if name in by_name or name.lower().startswith("pg_"):
            raise SqlRejected("ambiguous_name", f"Rename the subquery {name!r}.", is_mistake=True)

    used = set()
    for node in tree.find_all(exp.Table):
        if not node.db and node.name in ctes:
            continue
        schemas = by_name.get(node.name, [])
        if not node.db and len(schemas) == 1:
            # Always write the schema, so the database cannot pick a different table.
            node.set("db", exp.to_identifier(schemas[0], quoted=True))
        if node.db not in schemas:
            shown = f"{node.db}.{node.name}" if node.db else node.name
            raise SqlRejected(
                "unknown_table", f"The table {shown[:130]} is not available.", is_mistake=True
            )
        used.add(f"{node.db}.{node.name}")
    return used


def _check_columns(tree: exp.Query, document: SchemaDocument) -> None:
    _check_whole_rows(tree, document)
    known: dict[str, Any] = {}
    for table in document.tables:
        columns = {column.name: "text" for column in table.columns}
        known.setdefault(table.schema_name, {})[table.name] = columns
    try:
        # Works on a copy. We only want to know if every column can be found.
        qualify(
            tree.copy(),
            dialect="postgres",
            schema=MappingSchema(known, dialect="postgres", normalize=False),
            validate_qualify_columns=True,
        )
    except (SqlglotError, KeyError, RecursionError) as error:
        detail = str(error).split(". Line")[0].split("\n")[0][:200]
        raise SqlRejected(
            "unknown_column", f"A column could not be found. {detail}", is_mistake=True
        ) from None


def _check_whole_rows(tree: exp.Query, document: SchemaDocument) -> None:
    """Refuse `SELECT o FROM orders o`, which returns a whole row as one value."""
    sources = {node.alias_or_name for node in tree.find_all(exp.Table, exp.Subquery, exp.CTE)}
    real = {column.name for table in document.tables for column in table.columns}
    real |= {node.alias for node in tree.find_all(exp.Alias)}
    for column in tree.find_all(exp.Column):
        if not column.table and column.name in sources - real:
            raise SqlRejected(
                "unknown_column", f"{column.name} is a table, not a column.", is_mistake=True
            )


def _limit_rows(tree: exp.Query, row_limit: int) -> None:
    current = tree.args.get("limit")
    if current is not None and int(current.expression.name) <= row_limit:
        return
    tree.set("limit", exp.Limit(expression=exp.Literal.number(row_limit + 1)))
