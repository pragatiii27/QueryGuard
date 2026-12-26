"""Create the four database roles and two databases. Safe to run again.

It works best with a superuser. Hosted databases do not give you one. There, two extra locks
are left out, and `provision` returns False.
"""

import asyncpg

from app.connections.demo import DEMO_SCHEMA
from app.core.config import (
    APP_ROLE,
    DEMO_OWNER_ROLE,
    OWNER_ROLE,
    READONLY_ROLE,
    AdminSettings,
)

# PostgreSQL lets every role call these, and none of them needs a table grant.
# The large-object ones even let a "read-only" role write to disk.
BLOCKED_FUNCTION_PATTERN = "^(lo_.*|lowrite|pg_sleep.*|pg_(try_)?advisory_.*|pg_notify)$"


async def connect_admin(settings: AdminSettings, database: str | None = None) -> asyncpg.Connection:
    return await asyncpg.connect(
        host=settings.db_host,
        port=settings.db_port,
        user=settings.postgres_user,
        password=settings.postgres_password.get_secret_value(),
        database=database or settings.postgres_db,
        ssl=settings.db_tls,
        timeout=10,
    )


async def _is_superuser(conn: asyncpg.Connection) -> bool:
    return bool(await conn.fetchval("SELECT current_setting('is_superuser') = 'on'"))


async def _ensure_role(
    conn: asyncpg.Connection, role: str, password: str, is_superuser: bool
) -> None:
    exists = await conn.fetchval("SELECT 1 FROM pg_roles WHERE rolname = $1", role)
    # Role statements take no parameters, so PostgreSQL does the quoting itself.
    statement = await conn.fetchval(
        "SELECT format('%s ROLE %I LOGIN %s PASSWORD %L', $1::text, $2::text, $3::text, $4::text)",
        "ALTER" if exists else "CREATE",
        role,
        # Only a superuser may name these for a role that exists. New roles have none of them.
        "NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS" if is_superuser else "",
        password,
    )
    await conn.execute(statement)
    if not is_superuser:
        # An ordinary admin must join a role before it can set up things that the role owns.
        await conn.execute(f"GRANT {role} TO CURRENT_USER")


async def _ensure_database(
    conn: asyncpg.Connection, name: str, owner: str, allowed_role: str
) -> None:
    quoted = await conn.fetchval("SELECT quote_ident($1)", name)
    if not await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", name):
        await conn.execute(f"CREATE DATABASE {quoted} OWNER {owner}")
    # By default any role may connect to any database. Allow only the ones we name.
    await conn.execute(f"REVOKE ALL ON DATABASE {quoted} FROM PUBLIC")
    await conn.execute(f"GRANT CONNECT ON DATABASE {quoted} TO {allowed_role}")


async def _configure_app_database(settings: AdminSettings) -> None:
    conn = await connect_admin(settings, settings.app_db_name)
    try:
        await conn.execute(
            f"""
            REVOKE ALL ON SCHEMA public FROM PUBLIC;
            GRANT USAGE, CREATE ON SCHEMA public TO {OWNER_ROLE};
            GRANT USAGE ON SCHEMA public TO {APP_ROLE};
            ALTER DEFAULT PRIVILEGES FOR ROLE {OWNER_ROLE} IN SCHEMA public
                GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {APP_ROLE};
            """
        )
    finally:
        await conn.close()


async def _configure_demo_database(settings: AdminSettings) -> None:
    conn = await connect_admin(settings, settings.demo_db_name)
    try:
        await conn.execute(
            f"""
            REVOKE ALL ON SCHEMA public FROM PUBLIC;
            CREATE SCHEMA IF NOT EXISTS {DEMO_SCHEMA} AUTHORIZATION {DEMO_OWNER_ROLE};
            GRANT USAGE ON SCHEMA {DEMO_SCHEMA} TO {READONLY_ROLE};
            ALTER DEFAULT PRIVILEGES FOR ROLE {DEMO_OWNER_ROLE} IN SCHEMA {DEMO_SCHEMA}
                GRANT SELECT ON TABLES TO {READONLY_ROLE};
            """
        )
        if not await _is_superuser(conn):
            return
        functions = await conn.fetch(
            "SELECT oid::regprocedure::text AS signature FROM pg_proc "
            "WHERE pronamespace = 'pg_catalog'::regnamespace AND proname ~ $1",
            BLOCKED_FUNCTION_PATTERN,
        )
        for function in functions:
            await conn.execute(f"REVOKE EXECUTE ON FUNCTION {function['signature']} FROM PUBLIC")
    finally:
        await conn.close()


async def _set_readonly_guardrails(conn: asyncpg.Connection, is_superuser: bool) -> None:
    """Defaults that limit damage. A session can change most of these for itself, so the
    real boundary is the missing grants. temp_file_limit is the exception: only an admin
    can raise it."""
    settings = [
        "default_transaction_read_only = on",
        "statement_timeout = '15s'",
        "lock_timeout = '2s'",
        "idle_in_transaction_session_timeout = '30s'",
        "work_mem = '16MB'",
        "timezone = 'UTC'",
        "search_path = ''",
    ]
    if is_superuser:
        settings.append("temp_file_limit = '256MB'")
    for setting in settings:
        await conn.execute(f"ALTER ROLE {READONLY_ROLE} SET {setting}")
    await conn.execute(f"ALTER ROLE {READONLY_ROLE} CONNECTION LIMIT 20")


async def provision(settings: AdminSettings) -> bool:
    """Returns whether every lock could be set."""
    conn = await connect_admin(settings)
    try:
        is_superuser = await _is_superuser(conn)
        for role, password in (
            (OWNER_ROLE, settings.owner_db_password),
            (APP_ROLE, settings.app_db_password),
            (DEMO_OWNER_ROLE, settings.demo_owner_db_password),
            (READONLY_ROLE, settings.readonly_db_password),
        ):
            await _ensure_role(conn, role, password.get_secret_value(), is_superuser)
        await _set_readonly_guardrails(conn, is_superuser)
        await _ensure_database(conn, settings.app_db_name, OWNER_ROLE, APP_ROLE)
        await _ensure_database(conn, settings.demo_db_name, DEMO_OWNER_ROLE, READONLY_ROLE)
    finally:
        await conn.close()
    await _configure_app_database(settings)
    await _configure_demo_database(settings)
    return is_superuser
