"""Run validated SQL in a read-only transaction, with limits on time, cost and size."""

import asyncio
import json
import time
from dataclasses import dataclass
from typing import Any

import asyncpg

from app.connections.probe import Login
from app.core.config import Settings
from app.execution.pools import AnalyticsPools
from app.execution.values import kind_of, to_json
from app.sqlguard.validator import ValidatedQuery

MAX_RESULT_BYTES = 2_000_000
_BATCH = 100

MESSAGES = {
    "query_timeout": "The query took too long and was stopped. Try a smaller date range.",
    "query_too_heavy": "This query would be too heavy for the database, so it was not started.",
    "permission_denied": "The database login may not read this data.",
    "sql_error": "The database could not run this query.",
    "calculation_error": "The query hit a value it could not calculate with.",
    "database_error": "The database stopped the query.",
}


class ExecutionFailed(Exception):
    """`detail` is for the model's second try. Users only ever see `message`."""

    def __init__(self, code: str, detail: str | None = None) -> None:
        super().__init__(MESSAGES[code])
        self.code = code
        self.message = MESSAGES[code]
        self.detail = detail


@dataclass(frozen=True)
class ResultSet:
    columns: list[dict[str, str]]
    rows: list[list[Any]]
    is_truncated: bool
    byte_size: int
    duration_ms: int


class QueryExecutor:
    def __init__(self, pools: AnalyticsPools, settings: Settings) -> None:
        self._pools = pools
        self._timeout_seconds = settings.query_timeout_seconds
        self._max_cost = settings.max_plan_cost

    async def run(self, login: Login, query: ValidatedQuery) -> ResultSet:
        """Accepts only a ValidatedQuery, so unchecked text cannot get in by accident."""
        async with self._pools.connection(login) as conn:
            try:
                # The server enforces the limit. This one covers a server that hangs.
                async with asyncio.timeout(self._timeout_seconds + 5):
                    async with conn.transaction(readonly=True):
                        await self._prepare_session(conn)
                        await self._check_plan(conn, query)
                        return await self._fetch(conn, query)
            except TimeoutError:
                raise ExecutionFailed("query_timeout") from None
            except asyncpg.PostgresError as error:
                raise _translate(error) from None
            except (asyncpg.InterfaceError, OSError):
                raise ExecutionFailed("database_error") from None

    async def _prepare_session(self, conn: asyncpg.Connection) -> None:
        await conn.execute(
            f"SET LOCAL statement_timeout = {self._timeout_seconds * 1000};"
            "SET LOCAL lock_timeout = 2000;"
            "SET LOCAL TimeZone = 'UTC';"
            # Our SQL names every schema. This stops look-alike functions in other schemas.
            "SET LOCAL search_path = pg_catalog;"
            # Our writer escapes quotes by this rule, so make sure the server reads them so.
            "SET LOCAL standard_conforming_strings = on;"
        )

    async def _check_plan(self, conn: asyncpg.Connection, query: ValidatedQuery) -> None:
        """EXPLAIN plans the query without running it. It also finds type mistakes."""
        try:
            plan = await conn.fetchval("EXPLAIN (FORMAT JSON) " + query.sql)
        except asyncpg.SyntaxOrAccessError as error:
            if isinstance(error, asyncpg.InsufficientPrivilegeError):
                raise
            raise ExecutionFailed("sql_error", detail=(error.message or "")[:300]) from None
        if json.loads(plan)[0]["Plan"]["Total Cost"] > self._max_cost:
            raise ExecutionFailed("query_too_heavy")

    async def _fetch(self, conn: asyncpg.Connection, query: ValidatedQuery) -> ResultSet:
        start = time.perf_counter()
        statement = await conn.prepare(query.sql)
        columns = [
            {"name": attribute.name, "kind": kind_of(attribute.type.name)}
            for attribute in statement.get_attributes()
        ]
        rows: list[list[Any]] = []
        size = 0
        is_truncated = False
        cursor = await statement.cursor()
        # In batches, so a few huge rows cannot fill our memory before we notice.
        while not is_truncated and (batch := await cursor.fetch(_BATCH)):
            for record in batch:
                row = [to_json(value) for value in record]
                size += len(json.dumps(row, ensure_ascii=False).encode())
                if len(rows) == query.row_limit or size > MAX_RESULT_BYTES:
                    is_truncated = True
                    break
                rows.append(row)
        duration = round((time.perf_counter() - start) * 1000)
        return ResultSet(columns, rows, is_truncated, size, duration)


def _translate(error: asyncpg.PostgresError) -> ExecutionFailed:
    match error:
        case asyncpg.QueryCanceledError():
            return ExecutionFailed("query_timeout")
        case asyncpg.InsufficientPrivilegeError():
            return ExecutionFailed("permission_denied")
        case asyncpg.InsufficientResourcesError():
            return ExecutionFailed("query_too_heavy")
        case asyncpg.DataError():
            return ExecutionFailed("calculation_error")
        case _:
            return ExecutionFailed("database_error")
