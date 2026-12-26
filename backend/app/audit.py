"""Write audit events."""

import uuid
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession
from structlog.contextvars import get_contextvars

from app.models import AuditEvent


def record(
    session: AsyncSession,
    action: str,
    outcome: Literal["success", "failure"] = "success",
    *,
    user_id: uuid.UUID | None = None,
    workspace_id: uuid.UUID | None = None,
    resource: tuple[str, uuid.UUID] | None = None,
    **details: Any,
) -> None:
    """Add an event to the current transaction. The caller commits.

    `details` must never hold passwords, tokens or rows from a customer's database.
    """
    session.add(
        AuditEvent(
            action=action,
            outcome=outcome,
            user_id=user_id,
            workspace_id=workspace_id,
            resource_type=resource[0] if resource else None,
            resource_id=resource[1] if resource else None,
            request_id=get_contextvars().get("request_id"),
            details=details,
        )
    )
