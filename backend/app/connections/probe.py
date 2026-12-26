"""Connect to a customer's database and see how much power the login has."""

import ssl
from dataclasses import dataclass
from typing import Any

import asyncpg
from pydantic import SecretStr

from app.connections.errors import ConnectionProblem
from app.connections.hosts import Target

_CONNECT_TIMEOUT_SECONDS = 8

_PRIVILEGE_SQL = """
WITH tables AS (
    SELECT c.oid FROM pg_catalog.pg_class c
    JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
    WHERE c.relkind IN ('r', 'p', 'v', 'm', 'f')
      AND n.nspname NOT LIKE 'pg\\_%' AND n.nspname <> 'information_schema'
)
SELECT
    r.rolsuper OR r.rolcreaterole OR r.rolreplication OR EXISTS (
        SELECT 1 FROM pg_catalog.pg_roles d
        WHERE d.rolname IN ('pg_execute_server_program', 'pg_read_server_files',
                            'pg_write_server_files')
          AND pg_catalog.pg_has_role(r.oid, d.oid, 'MEMBER')
    ) AS too_powerful,
    r.rolcreatedb AS can_create_databases,
    r.rolbypassrls AS bypasses_row_security,
    EXISTS (
        SELECT 1 FROM tables t
        WHERE pg_catalog.has_table_privilege(t.oid, 'INSERT, UPDATE, DELETE, TRUNCATE')
           OR pg_catalog.has_any_column_privilege(t.oid, 'INSERT, UPDATE')
    ) AS can_write_tables,
    pg_catalog.has_database_privilege(pg_catalog.current_database(), 'CREATE') OR EXISTS (
        SELECT 1 FROM pg_catalog.pg_namespace n
        WHERE n.nspname NOT LIKE 'pg\\_%' AND n.nspname <> 'information_schema'
          AND pg_catalog.has_schema_privilege(n.oid, 'CREATE')
    ) AS can_create_objects
FROM pg_catalog.pg_roles r WHERE r.rolname = current_user
"""
_WARNING_CODES = (
    "can_write_tables",
    "can_create_objects",
    "can_create_databases",
    "bypasses_row_security",
)


@dataclass(frozen=True)
class Login:
    target: Target
    port: int
    database: str
    username: str
    password: SecretStr
    # Set for our own demo database, whose certificate we can check.
    tls: ssl.SSLContext | None = None


class _NamedTls(ssl.SSLContext):
    """TLS that announces the host name although we connect to its checked address.

    Hosted databases such as Neon use that name to find the right server.
    """

    hostname: str

    def wrap_bio(self, *args: Any, **kwargs: Any) -> ssl.SSLObject:
        kwargs["server_hostname"] = self.hostname
        return super().wrap_bio(*args, **kwargs)


def _tls(target: Target) -> ssl.SSLContext | str:
    if not target.is_public:
        return "prefer"
    context = _NamedTls(ssl.PROTOCOL_TLS_CLIENT)
    context.hostname = target.hostname
    # Encrypted, but the certificate is not checked: many databases use a private one.
    # docs/DESIGN.md lists this as a remaining risk.
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return context


def connect_options(login: Login) -> dict[str, Any]:
    return {
        "host": login.target.address,
        "port": login.port,
        "database": login.database,
        "user": login.username,
        "password": login.password.get_secret_value(),
        "ssl": login.tls or _tls(login.target),
        "timeout": _CONNECT_TIMEOUT_SECONDS,
        # Prepared statements that outlive a transaction break behind PgBouncer.
        "statement_cache_size": 0,
        "server_settings": {"application_name": "queryguard"},
    }


# Everything that can go wrong while connecting. Used with `connection_problem`.
CONNECT_ERRORS = (OSError, TimeoutError, ValueError, asyncpg.PostgresError, asyncpg.InterfaceError)


def connection_problem(error: Exception) -> ConnectionProblem:
    """Turn a driver error into our own words. The server's message is never shown."""
    match error:
        case asyncpg.InvalidAuthorizationSpecificationError():
            code = "login_failed"
        case asyncpg.InvalidCatalogNameError():
            code = "database_not_found"
        case asyncpg.TooManyConnectionsError():
            code = "too_many_connections"
        case TimeoutError():
            code = "timeout"
        case OSError():
            code = "tls_required" if "SSL upgrade" in str(error) else "unreachable"
        case _:
            code = "connection_failed"
    return ConnectionProblem(code)


async def open_connection(login: Login) -> asyncpg.Connection:
    try:
        return await asyncpg.connect(
            **connect_options(login), command_timeout=_CONNECT_TIMEOUT_SECONDS
        )
    except CONNECT_ERRORS as error:
        raise connection_problem(error) from None


async def check_login(login: Login) -> list[str]:
    """Return warning codes. Refuses logins that could take over the server."""
    conn = await open_connection(login)
    try:
        async with conn.transaction(readonly=True):
            row = await conn.fetchrow(_PRIVILEGE_SQL)
    except (asyncpg.PostgresError, asyncpg.InterfaceError, OSError, TimeoutError):
        raise ConnectionProblem("connection_failed") from None
    finally:
        # terminate() instead of close(): a stuck server must not keep us waiting.
        conn.terminate()
    if row is None:
        raise ConnectionProblem("connection_failed")
    if row["too_powerful"]:
        raise ConnectionProblem("role_too_powerful")
    return [code for code in _WARNING_CODES if row[code]]
