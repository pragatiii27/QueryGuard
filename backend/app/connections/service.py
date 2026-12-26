"""Add, test and delete database connections. Every query is limited to one workspace."""

import uuid
from datetime import UTC, datetime

from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app import audit
from app.api.dependencies import Access
from app.connections.crypto import CredentialVault, DecryptionError
from app.connections.demo import demo_connection, demo_login
from app.connections.errors import ConnectionProblem
from app.connections.hosts import resolve
from app.connections.probe import Login, check_login
from app.core.config import Settings
from app.core.errors import AppError
from app.models import DatabaseConnection, SchemaSnapshot
from app.schema.document import SchemaDocument
from app.schema.service import latest_snapshot, read_schema, save_snapshot


async def get_connection(
    session: AsyncSession, access: Access, connection_id: uuid.UUID
) -> DatabaseConnection:
    connection = await session.scalar(
        select(DatabaseConnection).where(
            DatabaseConnection.id == connection_id,
            DatabaseConnection.workspace_id == access.workspace.id,
        )
    )
    if connection is None:
        raise AppError("connection_not_found", "Connection not found.", 404)
    return connection


async def list_connections(
    session: AsyncSession, access: Access, limit: int, offset: int
) -> tuple[list[DatabaseConnection], int]:
    mine = DatabaseConnection.workspace_id == access.workspace.id
    total = await session.scalar(select(func.count(DatabaseConnection.id)).where(mine))
    rows = await session.scalars(
        select(DatabaseConnection)
        .where(mine)
        .order_by(DatabaseConnection.created_at, DatabaseConnection.id)
        .limit(limit)
        .offset(offset)
    )
    return list(rows), total or 0


async def build_login(
    connection: DatabaseConnection, settings: Settings, vault: CredentialVault
) -> Login:
    """Decrypt the password and check the host. Runs before every single connection."""
    if connection.is_demo:
        return demo_login(settings)
    try:
        password = vault.decrypt(connection)
    except DecryptionError:
        raise ConnectionProblem("credentials_unreadable") from None
    return Login(
        target=await resolve(
            connection.host, connection.port, allow_private=settings.allow_private_db_hosts
        ),
        port=connection.port,
        database=connection.database_name,
        username=connection.username,
        password=password,
    )


async def _check(
    session: AsyncSession,
    connection: DatabaseConnection,
    settings: Settings,
    vault: CredentialVault,
) -> list[str]:
    # Give our own database connection back first. The customer's server may take seconds,
    # and waiting with it in hand would let a few slow hosts block everyone.
    await session.commit()
    return await check_login(await build_login(connection, settings, vault))


async def add_connection(
    session: AsyncSession,
    access: Access,
    settings: Settings,
    vault: CredentialVault,
    *,
    name: str,
    host: str,
    port: int,
    database_name: str,
    username: str,
    password: SecretStr,
) -> DatabaseConnection:
    """Test the details, then save them. A connection that does not work is not stored."""
    connection = DatabaseConnection(
        id=uuid.uuid4(),
        workspace_id=access.workspace.id,
        created_by=access.user.id,
        name=name,
        host=host,
        port=port,
        database_name=database_name,
        username=username,
        is_demo=False,
        excluded_tables=[],
        allowed_schemas=[],
        share_results_with_llm=False,
    )
    connection.encrypted_password = vault.encrypt(connection, password)
    try:
        connection.privilege_warnings = await _check(session, connection, settings, vault)
    except ConnectionProblem as problem:
        _audit(session, access, "connection.create", connection.id, reason=problem.code)
        await session.commit()
        raise
    connection.status = "ok"
    connection.last_checked_at = datetime.now(UTC)
    return await _save(session, access, connection)


async def add_demo(session: AsyncSession, access: Access, settings: Settings) -> DatabaseConnection:
    exists = await session.scalar(
        select(DatabaseConnection.id).where(
            DatabaseConnection.workspace_id == access.workspace.id, DatabaseConnection.is_demo
        )
    )
    if exists:
        raise AppError("demo_exists", "This workspace already has the demo database.", 409)
    connection = demo_connection(settings)
    connection.id = uuid.uuid4()
    connection.workspace_id = access.workspace.id
    connection.created_by = access.user.id
    return await _save(session, access, connection)


async def _save(
    session: AsyncSession, access: Access, connection: DatabaseConnection
) -> DatabaseConnection:
    session.add(connection)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError(
            "name_taken", "This workspace already has a connection with this name.", 409
        ) from None
    _audit(session, access, "connection.create", connection.id)
    await session.commit()
    return connection


async def test_connection(
    session: AsyncSession,
    access: Access,
    settings: Settings,
    vault: CredentialVault,
    connection_id: uuid.UUID,
) -> tuple[DatabaseConnection, ConnectionProblem | None]:
    connection = await get_connection(session, access, connection_id)
    problem = None
    warnings = connection.privilege_warnings
    try:
        warnings = await _check(session, connection, settings, vault)
    except ConnectionProblem as error:
        problem = error
    # Look it up again, because someone may have deleted it while we were waiting.
    connection = await get_connection(session, access, connection_id)
    connection.status = "failed" if problem else "ok"
    connection.privilege_warnings = warnings
    connection.last_checked_at = datetime.now(UTC)
    _audit(
        session, access, "connection.test", connection.id, reason=problem.code if problem else None
    )
    await session.commit()
    return connection, problem


async def refresh_schema(
    session: AsyncSession,
    access: Access,
    settings: Settings,
    vault: CredentialVault,
    connection_id: uuid.UUID,
) -> tuple[DatabaseConnection, SchemaSnapshot]:
    connection = await get_connection(session, access, connection_id)
    await session.commit()
    login = await build_login(connection, settings, vault)
    document = await read_schema(login, connection.allowed_schemas)
    connection = await get_connection(session, access, connection_id)
    snapshot = await save_snapshot(session, connection, document)
    _audit(session, access, "connection.refresh_schema", connection_id)
    await session.commit()
    return connection, snapshot


async def get_schema(
    session: AsyncSession, access: Access, connection_id: uuid.UUID
) -> tuple[DatabaseConnection, SchemaSnapshot]:
    connection = await get_connection(session, access, connection_id)
    snapshot = await latest_snapshot(session, access.workspace.id, connection_id)
    if snapshot is None:
        raise AppError("schema_missing", "The tables have not been read yet.", 404)
    return connection, snapshot


async def update_connection(
    session: AsyncSession,
    access: Access,
    connection_id: uuid.UUID,
    *,
    share_results_with_llm: bool | None,
    excluded_tables: list[str] | None,
) -> DatabaseConnection:
    connection = await get_connection(session, access, connection_id)
    if share_results_with_llm is not None:
        connection.share_results_with_llm = share_results_with_llm
    if excluded_tables is not None:
        snapshot = await latest_snapshot(session, access.workspace.id, connection_id)
        known = SchemaDocument.model_validate(snapshot.document).names() if snapshot else set()
        # A name we do not know would look like protection without giving any.
        if unknown := set(excluded_tables) - known - set(connection.excluded_tables):
            raise AppError("unknown_table", f"Unknown table: {min(unknown)}.", 422)
        connection.excluded_tables = sorted(set(excluded_tables))
    _audit(session, access, "connection.update", connection_id)
    await session.commit()
    return connection


async def delete_connection(
    session: AsyncSession, access: Access, connection_id: uuid.UUID
) -> None:
    connection = await get_connection(session, access, connection_id)
    await session.delete(connection)
    _audit(session, access, "connection.delete", connection_id)
    await session.commit()


def _audit(
    session: AsyncSession,
    access: Access,
    action: str,
    connection_id: uuid.UUID,
    reason: str | None = None,
) -> None:
    details = {"reason": reason} if reason else {}
    audit.record(
        session,
        action,
        "failure" if reason else "success",
        user_id=access.user.id,
        workspace_id=access.workspace.id,
        resource=("connection", connection_id),
        **details,
    )
