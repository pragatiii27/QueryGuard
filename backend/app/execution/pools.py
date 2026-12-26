"""Reuse connections to customer databases, a few per database."""

import asyncio
import hashlib
from collections import OrderedDict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import asyncpg

from app.connections.probe import CONNECT_ERRORS, Login, connect_options, connection_problem

MAX_POOLS = 50
CONNECTIONS_PER_POOL = 4
_IDLE_SECONDS = 60
_ACQUIRE_TIMEOUT_SECONDS = 12


class _Connection(asyncpg.Connection):  # type: ignore[misc]
    """The driver's own clean-up calls advisory lock functions, which hardened databases such
    as our demo do not allow. Read-only queries need only their settings put back."""

    def get_reset_query(self) -> str:
        return "RESET ALL"


def _key(login: Login) -> str:
    # A new password or address gives a new key, so an old connection is never reused for it.
    parts = (
        login.target.hostname,
        login.target.address,
        str(login.port),
        login.database,
        login.username,
        login.password.get_secret_value(),
    )
    return hashlib.sha256("\0".join(parts).encode()).hexdigest()


class AnalyticsPools:
    def __init__(self) -> None:
        self._pools: OrderedDict[str, asyncpg.Pool] = OrderedDict()
        self._lock = asyncio.Lock()
        self._closing: set[asyncio.Task[None]] = set()

    async def _pool(self, login: Login) -> asyncpg.Pool:
        key = _key(login)
        async with self._lock:
            pool = self._pools.get(key)
            if pool is None:
                # min_size=0: nothing connects until it is needed.
                pool = await asyncpg.create_pool(
                    **connect_options(login),
                    connection_class=_Connection,
                    min_size=0,
                    max_size=CONNECTIONS_PER_POOL,
                    max_inactive_connection_lifetime=_IDLE_SECONDS,
                )
                self._pools[key] = pool
            self._pools.move_to_end(key)
            if len(self._pools) > MAX_POOLS:
                _, oldest = self._pools.popitem(last=False)
                task = asyncio.create_task(oldest.close())
                self._closing.add(task)
                task.add_done_callback(self._closing.discard)
            return pool

    @asynccontextmanager
    async def connection(self, login: Login) -> AsyncIterator[asyncpg.Connection]:
        pool = await self._pool(login)
        try:
            conn = await pool.acquire(timeout=_ACQUIRE_TIMEOUT_SECONDS)
        except CONNECT_ERRORS as error:
            raise connection_problem(error) from None
        try:
            yield conn
        finally:
            try:
                await pool.release(conn, timeout=5)
            except CONNECT_ERRORS:
                # The connection broke. Drop it, and let the query's own error be seen.
                conn.terminate()

    async def close(self) -> None:
        pools = list(self._pools.values())
        self._pools.clear()
        for pool in pools:
            pool.terminate()
