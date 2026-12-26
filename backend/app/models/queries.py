"""Questions, their short-lived results, and saved queries."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAt, Timestamps, UuidPk, one_of

QUERY_STATUSES = (
    "queued",
    "generating",
    "validating",
    "executing",
    "explaining",
    "succeeded",
    "needs_clarification",
    "cannot_answer",
    "rejected",
    "failed",
)


class Query(CreatedAt, Base):
    __tablename__ = "queries"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id"),
        # The database itself refuses a query that points at another workspace's data.
        # Only the second column is cleared on delete, so history outlives the connection.
        ForeignKeyConstraint(
            ["workspace_id", "connection_id"],
            ["database_connections.workspace_id", "database_connections.id"],
            ondelete="SET NULL (connection_id)",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "parent_query_id"],
            ["queries.workspace_id", "queries.id"],
            ondelete="SET NULL (parent_query_id)",
        ),
        CheckConstraint(one_of("status", *QUERY_STATUSES), name="status"),
        CheckConstraint(
            one_of("validation_status", "pending", "passed", "rejected"),
            name="validation_status",
        ),
        CheckConstraint(
            one_of("origin", "ask", "reply", "follow_up", "rerun", "saved"), name="origin"
        ),
    )

    id: Mapped[UuidPk]
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    connection_id: Mapped[uuid.UUID | None]
    # Set for re-runs and for answers to a clarification question.
    parent_query_id: Mapped[uuid.UUID | None]

    origin: Mapped[str] = mapped_column(String(16), server_default="ask")

    question: Mapped[str] = mapped_column(Text)
    # What the user said when we asked back.
    reply: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), server_default="queued")
    validation_status: Mapped[str] = mapped_column(String(16), server_default="pending")

    generated_sql: Mapped[str | None] = mapped_column(Text)
    # What really ran, after the validator added the row limit.
    executed_sql: Mapped[str | None] = mapped_column(Text)
    sql_explanation: Mapped[str | None] = mapped_column(Text)
    relevant_tables: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'"))
    assumptions: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'"))
    clarification_question: Mapped[str | None] = mapped_column(Text)
    answer: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    chart: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)

    row_count: Mapped[int | None]
    is_truncated: Mapped[bool | None]
    generation_ms: Mapped[int | None]
    execution_ms: Mapped[int | None]
    llm_provider: Mapped[str | None] = mapped_column(String(32))
    llm_model: Mapped[str | None] = mapped_column(String(120))
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    completed_at: Mapped[datetime | None]


Index("ix_queries_history", Query.workspace_id, Query.created_at.desc())
Index("ix_queries_connection", Query.workspace_id, Query.connection_id)
Index("ix_queries_parent", Query.workspace_id, Query.parent_query_id)


class QueryResult(CreatedAt, Base):
    """Returned rows. Kept apart from history so they can expire on their own."""

    __tablename__ = "query_results"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "query_id"],
            ["queries.workspace_id", "queries.id"],
            ondelete="CASCADE",
        ),
        Index("ix_query_results_owner", "workspace_id", "query_id"),
    )

    query_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    workspace_id: Mapped[uuid.UUID]
    columns: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    rows: Mapped[list[list[Any]]] = mapped_column(JSONB)
    byte_size: Mapped[int]
    # Required on purpose: no result can be stored without an end date.
    expires_at: Mapped[datetime] = mapped_column(index=True)


class SavedQuery(Timestamps, Base):
    __tablename__ = "saved_queries"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "connection_id"],
            ["database_connections.workspace_id", "database_connections.id"],
            ondelete="CASCADE",
        ),
        Index("ix_saved_queries_connection", "workspace_id", "connection_id"),
    )

    id: Mapped[UuidPk]
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    connection_id: Mapped[uuid.UUID]
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    question: Mapped[str] = mapped_column(Text)
    # Validated again on every run. Being saved does not make it trusted.
    sql: Mapped[str] = mapped_column(Text)
