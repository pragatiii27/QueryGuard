"""Audit trail. The API's database role can add and read rows, never change them."""

import uuid
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAt, UuidPk, one_of


class AuditEvent(CreatedAt, Base):
    __tablename__ = "audit_events"
    __table_args__ = (CheckConstraint(one_of("outcome", "success", "failure"), name="outcome"),)

    id: Mapped[UuidPk]
    # Both can be empty, for example after a failed login with an unknown email.
    workspace_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workspaces.id", ondelete="SET NULL")
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    action: Mapped[str] = mapped_column(String(64))
    outcome: Mapped[str] = mapped_column(String(16))
    resource_type: Mapped[str | None] = mapped_column(String(32))
    resource_id: Mapped[uuid.UUID | None]
    request_id: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'"))


Index("ix_audit_events_timeline", AuditEvent.workspace_id, AuditEvent.created_at.desc())
