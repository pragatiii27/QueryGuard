"""Read tables, columns, keys and comments from PostgreSQL's catalog."""

import re

import asyncpg

from app.schema.document import Column, ForeignKey, SchemaDocument, Table

MAX_TABLES = 2_000
MAX_COMMENT_LENGTH = 300
MAX_CHECKS = 10

# Only columns the login may read are listed, so the AI never hears about the others.
_COLUMNS_SQL = """
SELECT n.nspname AS schema_name, c.relname AS table_name, c.oid AS table_oid,
       CASE c.relkind WHEN 'v' THEN 'view' WHEN 'm' THEN 'view' ELSE 'table' END AS kind,
       pg_catalog.obj_description(c.oid, 'pg_class') AS table_comment,
       a.attname AS column_name,
       pg_catalog.format_type(a.atttypid, a.atttypmod) AS type,
       NOT a.attnotnull AS nullable,
       pg_catalog.col_description(c.oid, a.attnum) AS column_comment
FROM pg_catalog.pg_class c
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
JOIN pg_catalog.pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
WHERE c.relkind IN ('r', 'p', 'v', 'm', 'f') AND NOT c.relispartition
  AND n.nspname NOT LIKE 'pg\\_%' AND n.nspname <> 'information_schema'
  AND (pg_catalog.cardinality($1::text[]) = 0 OR n.nspname = ANY($1::text[]))
  AND pg_catalog.has_schema_privilege(n.oid, 'USAGE')
  AND pg_catalog.has_column_privilege(c.oid, a.attnum, 'SELECT')
ORDER BY n.nspname, c.relname, a.attnum
"""

_KEYS_SQL = """
SELECT k.conrelid AS table_oid, k.contype::text AS kind, k.confrelid AS target_oid,
       pg_catalog.pg_get_constraintdef(k.oid) AS definition,
       ARRAY(SELECT a.attname::text FROM pg_catalog.unnest(k.conkey) WITH ORDINALITY u(num, i)
             JOIN pg_catalog.pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = u.num
             ORDER BY u.i) AS columns,
       ARRAY(SELECT a.attname::text FROM pg_catalog.unnest(k.confkey) WITH ORDINALITY u(num, i)
             JOIN pg_catalog.pg_attribute a ON a.attrelid = k.confrelid AND a.attnum = u.num
             ORDER BY u.i) AS target_columns
FROM pg_catalog.pg_constraint k
WHERE k.contype IN ('p', 'f', 'c') AND k.conrelid = ANY($1::oid[])
ORDER BY k.conname
"""


def _clean(comment: str | None) -> str | None:
    """Comments are written by strangers and end up in a prompt, so keep them short."""
    if not comment:
        return None
    text = re.sub(r"\s+", " ", "".join(c if c.isprintable() else " " for c in comment)).strip()
    return text[:MAX_COMMENT_LENGTH] or None


async def discover(conn: asyncpg.Connection, allowed_schemas: list[str]) -> SchemaDocument:
    tables: dict[int, Table] = {}
    for row in await conn.fetch(_COLUMNS_SQL, allowed_schemas):
        table = tables.get(row["table_oid"])
        if table is None:
            if len(tables) == MAX_TABLES:
                break
            table = tables[row["table_oid"]] = Table(
                schema_name=row["schema_name"],
                name=row["table_name"],
                kind=row["kind"],
                comment=_clean(row["table_comment"]),
                columns=[],
            )
        table.columns.append(
            Column(
                name=row["column_name"],
                type=row["type"],
                nullable=row["nullable"],
                comment=_clean(row["column_comment"]),
            )
        )

    for row in await conn.fetch(_KEYS_SQL, list(tables)):
        table = tables[row["table_oid"]]
        readable = {column.name for column in table.columns}
        if not readable.issuperset(row["columns"]):
            continue
        if row["kind"] == "p":
            table.primary_key = row["columns"]
        elif row["kind"] == "c":
            if len(table.checks) < MAX_CHECKS and (check := _clean(row["definition"])):
                table.checks.append(check)
        elif target := tables.get(row["target_oid"]):
            table.foreign_keys.append(
                ForeignKey(
                    columns=row["columns"],
                    references=target.full_name,
                    referenced_columns=row["target_columns"],
                )
            )
    return SchemaDocument(tables=list(tables.values()))
