"""What each database role can and cannot do. Real PostgreSQL, no mocks.

These run raw SQL on purpose. They prove the database protects itself even if every check
in the application were bypassed.
"""

import asyncpg
import pytest

from app.core.config import APP_ROLE, READONLY_ROLE, AdminSettings
from tests.conftest import Connect

pytestmark = pytest.mark.postgres

DENIED = asyncpg.InsufficientPrivilegeError


async def test_readonly_role_can_read_the_shop(readonly: asyncpg.Connection) -> None:
    assert await readonly.fetchval("SELECT count(*) FROM shop.orders") == 12_000


WRITES = [
    "INSERT INTO shop.regions VALUES (99, 'x')",
    "UPDATE shop.orders SET total_amount = 0",
    "DELETE FROM shop.orders",
    "TRUNCATE shop.orders",
    "DROP TABLE shop.orders",
    "ALTER TABLE shop.orders ADD COLUMN x int",
    "CREATE TABLE shop.x (id int)",
    "CREATE TABLE public.x (id int)",
    "CREATE TEMP TABLE x (id int)",
    "CREATE SCHEMA x",
    "WITH gone AS (DELETE FROM shop.orders RETURNING *) SELECT count(*) FROM gone",
]


@pytest.mark.parametrize("sql", WRITES)
async def test_writes_fail_even_with_read_only_mode_off(
    readonly: asyncpg.Connection, sql: str
) -> None:
    # Any session may switch this setting off, so the grants alone must hold.
    await readonly.execute("SET default_transaction_read_only = off")
    with pytest.raises(DENIED):
        await readonly.execute(sql)


async def test_read_only_mode_is_on_by_default(readonly: asyncpg.Connection) -> None:
    assert await readonly.fetchval("SHOW transaction_read_only") == "on"


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT pg_sleep(1)",
        "SELECT lo_create(0)",
        "SELECT lo_from_bytea(0, 'x')",
        "SELECT pg_advisory_lock(1)",
        "SELECT pg_try_advisory_xact_lock(1)",
        "SELECT pg_notify('a', 'b')",
        "SELECT pg_read_file('/etc/passwd')",
        "SELECT pg_ls_dir('/')",
        "SELECT rolpassword FROM pg_authid",
        "COPY shop.orders TO PROGRAM 'cat'",
        "COPY shop.regions FROM '/etc/passwd'",
    ],
)
async def test_dangerous_functions_are_blocked(readonly: asyncpg.Connection, sql: str) -> None:
    await readonly.execute("SET default_transaction_read_only = off")
    with pytest.raises(DENIED):
        await readonly.execute(sql)


async def test_slow_queries_are_cancelled(readonly: asyncpg.Connection) -> None:
    assert await readonly.fetchval("SHOW statement_timeout") == "15s"
    await readonly.execute("SET statement_timeout = '200ms'")
    with pytest.raises(asyncpg.QueryCanceledError):
        await readonly.fetchval("SELECT count(*) FROM shop.orders a, shop.orders b, shop.orders c")


async def test_role_cannot_raise_its_own_disk_limit(readonly: asyncpg.Connection) -> None:
    with pytest.raises(DENIED):
        await readonly.execute("SET temp_file_limit = -1")


async def test_databases_are_closed_to_the_wrong_role(
    connect: Connect, database: AdminSettings
) -> None:
    with pytest.raises(DENIED):
        await connect(READONLY_ROLE, database.app_db_name)
    with pytest.raises(DENIED):
        await connect(APP_ROLE, database.demo_db_name)


async def test_app_role_cannot_change_tables(app_conn: asyncpg.Connection) -> None:
    with pytest.raises(DENIED):
        await app_conn.execute("DROP TABLE users")


async def test_no_role_is_privileged(app_conn: asyncpg.Connection) -> None:
    privileged = await app_conn.fetch(
        "SELECT rolname FROM pg_roles WHERE rolname LIKE 'queryguard%' "
        "AND (rolsuper OR rolcreaterole OR rolcreatedb OR rolreplication OR rolbypassrls)"
    )
    assert privileged == []
