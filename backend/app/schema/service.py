"""Keep a copy of each connection's schema, and refresh it when asked or when it is old."""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta

import asyncpg
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.connections.errors import ConnectionProblem
from app.connections.probe import Login, open_connection
from app.models import DatabaseConnection, SchemaSnapshot
from app.schema.discovery import discover
from app.schema.document import SchemaDocument

MAX_AGE = timedelta(hours=24)


async def latest_snapshot(
    session: AsyncSession, workspace_id: uuid.UUID, connection_id: uuid.UUID
) -> SchemaSnapshot | None:
    snapshot: SchemaSnapshot | None = await session.scalar(
        select(SchemaSnapshot)
        .where(
            SchemaSnapshot.workspace_id == workspace_id,
            SchemaSnapshot.connection_id == connection_id,
        )
        .order_by(SchemaSnapshot.created_at.desc())
        .limit(1)
    )
    return snapshot


async def read_schema(login: Login, allowed_schemas: list[str]) -> SchemaDocument:
    conn = await open_connection(login)
    try:
        async with conn.transaction(readonly=True):
            return await discover(conn, allowed_schemas)
    except (asyncpg.PostgresError, asyncpg.InterfaceError, OSError, TimeoutError):
        raise ConnectionProblem("schema_unreadable") from None
    finally:
        conn.terminate()


async def save_snapshot(
    session: AsyncSession, connection: DatabaseConnection, document: SchemaDocument
) -> SchemaSnapshot:
    """Replace the stored copy. The caller commits."""
    owner = (
        SchemaSnapshot.workspace_id == connection.workspace_id,
        SchemaSnapshot.connection_id == connection.id,
    )
    await session.execute(delete(SchemaSnapshot).where(*owner))
    body = document.model_dump(mode="json")
    snapshot = SchemaSnapshot(
        workspace_id=connection.workspace_id,
        connection_id=connection.id,
        content_hash=hashlib.sha256(document.model_dump_json().encode()).hexdigest(),
        table_count=len(document.tables),
        document=body,
        created_at=datetime.now(UTC),
    )
    session.add(snapshot)
    return snapshot


def is_fresh(snapshot: SchemaSnapshot | None) -> bool:
    return snapshot is not None and datetime.now(UTC) - snapshot.created_at < MAX_AGE
