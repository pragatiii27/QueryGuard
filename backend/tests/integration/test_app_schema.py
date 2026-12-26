"""Rules enforced by the application database itself. Real PostgreSQL, no mocks."""

import asyncio
import uuid

import asyncpg
import pytest
from alembic import command

from app.core.config import OWNER_ROLE, AdminSettings
from app.db.migrations import alembic_config
from tests.conftest import Connect

pytestmark = pytest.mark.postgres


async def add_workspace(conn: asyncpg.Connection, name: str = "Acme") -> uuid.UUID:
    return await conn.fetchval("INSERT INTO workspaces (name) VALUES ($1) RETURNING id", name)


async def add_connection(conn: asyncpg.Connection, workspace: uuid.UUID) -> uuid.UUID:
    return await conn.fetchval(
        "INSERT INTO database_connections "
        "(workspace_id, name, is_demo, host, port, database_name, username) "
        "VALUES ($1, 'demo', true, 'localhost', 5432, 'demo', 'reader') RETURNING id",
        workspace,
    )


async def add_query(
    conn: asyncpg.Connection, workspace: uuid.UUID, connection: uuid.UUID
) -> uuid.UUID:
    return await conn.fetchval(
        "INSERT INTO queries (workspace_id, connection_id, question) "
        "VALUES ($1, $2, 'How many orders?') RETURNING id",
        workspace,
        connection,
    )


async def test_query_cannot_use_another_workspaces_connection(
    app_conn: asyncpg.Connection,
) -> None:
    mine, theirs = await add_workspace(app_conn), await add_workspace(app_conn, "Other")
    their_connection = await add_connection(app_conn, theirs)
    with pytest.raises(asyncpg.ForeignKeyViolationError):
        await add_query(app_conn, mine, their_connection)


async def test_result_cannot_be_filed_under_another_workspace(
    app_conn: asyncpg.Connection,
) -> None:
    mine, theirs = await add_workspace(app_conn), await add_workspace(app_conn, "Other")
    query = await add_query(app_conn, theirs, await add_connection(app_conn, theirs))
    with pytest.raises(asyncpg.ForeignKeyViolationError):
        await app_conn.execute(
            "INSERT INTO query_results "
            "(query_id, workspace_id, columns, rows, byte_size, expires_at) "
            "VALUES ($1, $2, '[]', '[]', 0, now())",
            query,
            mine,
        )


async def test_history_outlives_a_deleted_connection(app_conn: asyncpg.Connection) -> None:
    workspace = await add_workspace(app_conn)
    connection = await add_connection(app_conn, workspace)
    query = await add_query(app_conn, workspace, connection)
    await app_conn.execute("DELETE FROM database_connections WHERE id = $1", connection)
    row = await app_conn.fetchrow("SELECT * FROM queries WHERE id = $1", query)
    assert row["workspace_id"] == workspace
    assert row["connection_id"] is None


async def test_results_need_an_expiry_date(app_conn: asyncpg.Connection) -> None:
    workspace = await add_workspace(app_conn)
    query = await add_query(app_conn, workspace, await add_connection(app_conn, workspace))
    with pytest.raises(asyncpg.NotNullViolationError):
        await app_conn.execute(
            "INSERT INTO query_results (query_id, workspace_id, columns, rows, byte_size) "
            "VALUES ($1, $2, '[]', '[]', 0)",
            query,
            workspace,
        )


async def test_emails_are_unique_ignoring_case(app_conn: asyncpg.Connection) -> None:
    sql = "INSERT INTO users (email, display_name, password_hash) VALUES ($1, 'A', 'x')"
    await app_conn.execute(sql, "Asha@example.com")
    with pytest.raises(asyncpg.UniqueViolationError):
        await app_conn.execute(sql, "asha@example.com")


async def test_normal_connection_must_store_an_encrypted_password(
    app_conn: asyncpg.Connection,
) -> None:
    with pytest.raises(asyncpg.CheckViolationError):
        await app_conn.execute(
            "INSERT INTO database_connections "
            "(workspace_id, name, host, port, database_name, username) "
            "VALUES ($1, 'x', 'h', 5432, 'd', 'u')",
            await add_workspace(app_conn),
        )


@pytest.mark.parametrize(
    "sql", ["UPDATE audit_events SET action = 'x'", "DELETE FROM audit_events"]
)
async def test_app_role_cannot_rewrite_the_audit_log(
    app_conn: asyncpg.Connection, sql: str
) -> None:
    await app_conn.execute("INSERT INTO audit_events (action, outcome) VALUES ('a', 'success')")
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        await app_conn.execute(sql)


async def test_audit_log_outlives_a_deleted_workspace(app_conn: asyncpg.Connection) -> None:
    workspace = await add_workspace(app_conn)
    event = await app_conn.fetchval(
        "INSERT INTO audit_events (workspace_id, action, outcome) "
        "VALUES ($1, 'workspace.delete', 'success') RETURNING id",
        workspace,
    )
    await app_conn.execute("DELETE FROM workspaces WHERE id = $1", workspace)
    row = await app_conn.fetchrow("SELECT * FROM audit_events WHERE id = $1", event)
    assert row["workspace_id"] is None


async def test_every_foreign_key_has_an_index(connect: Connect, database: AdminSettings) -> None:
    """Without one, deleting a parent row scans the whole child table."""
    conn = await connect(OWNER_ROLE, database.app_db_name)
    missing = await conn.fetch(
        """
        SELECT c.conname FROM pg_constraint c
        WHERE c.contype = 'f' AND c.connamespace = 'public'::regnamespace
          AND NOT EXISTS (
            SELECT 1 FROM pg_index i WHERE i.indrelid = c.conrelid
              AND (string_to_array(i.indkey::text, ' ')::smallint[])[1:cardinality(c.conkey)]
                  @> c.conkey)
        """
    )
    await conn.close()
    assert [row["conname"] for row in missing] == []


async def test_migrations_match_models_and_can_be_undone(database: AdminSettings) -> None:
    # Alembic starts its own event loop, so it needs its own thread.
    config = alembic_config()
    await asyncio.to_thread(command.check, config)
    await asyncio.to_thread(command.downgrade, config, "base")
    await asyncio.to_thread(command.upgrade, config, "head")
    await asyncio.to_thread(command.check, config)
