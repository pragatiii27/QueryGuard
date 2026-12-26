"""Customer database connections and the schema discovered from them."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAt, Timestamps, UuidPk, one_of


class DatabaseConnection(Timestamps, Base):
    __tablename__ = "database_connections"
    __table_args__ = (
        UniqueConstraint("workspace_id", "name"),
        # Target of the composite foreign keys that keep workspaces apart.
        UniqueConstraint("workspace_id", "id"),
        CheckConstraint("port BETWEEN 1 AND 65535", name="port"),
        CheckConstraint(one_of("status", "untested", "ok", "failed"), name="status"),
        # The demo connection reads its login from settings, every other one stores it.
        CheckConstraint("is_demo OR encrypted_password IS NOT NULL", name="has_password"),
    )

    id: Mapped[UuidPk]
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    is_demo: Mapped[bool] = mapped_column(server_default=text("false"))
    host: Mapped[str] = mapped_column(String(255))
    port: Mapped[int]
    database_name: Mapped[str] = mapped_column(String(63))
    username: Mapped[str] = mapped_column(String(63))
    encrypted_password: Mapped[bytes | None] = mapped_column(LargeBinary)
    allowed_schemas: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'"))
    status: Mapped[str] = mapped_column(String(16), server_default="untested")
    last_checked_at: Mapped[datetime | None]
    # What the role can do beyond SELECT, found by the connection test.
    privilege_warnings: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'"))
    # Result rows go to the LLM provider only when the workspace allows it.
    share_results_with_llm: Mapped[bool] = mapped_column(server_default=text("false"))
    # Tables such as "hr.salaries" that must never be used for questions.
    excluded_tables: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'"))
    # "Today" for fixed datasets, so "last month" still means something on demo data.
    reference_date: Mapped[date | None]


class SchemaSnapshot(CreatedAt, Base):
    """One discovered schema, stored as a single document.

    It is always read and replaced as a whole, so splitting it into table and column rows
    would add joins without adding value.
    """

    __tablename__ = "schema_snapshots"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "connection_id"],
            ["database_connections.workspace_id", "database_connections.id"],
            ondelete="CASCADE",
        ),
    )

    id: Mapped[UuidPk]
    workspace_id: Mapped[uuid.UUID]
    connection_id: Mapped[uuid.UUID]
    content_hash: Mapped[str] = mapped_column(String(64))
    table_count: Mapped[int]
    document: Mapped[dict[str, Any]] = mapped_column(JSONB)


Index(
    "ix_schema_snapshots_latest",
    SchemaSnapshot.workspace_id,
    SchemaSnapshot.connection_id,
    SchemaSnapshot.created_at.desc(),
)
