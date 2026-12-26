"""Count attempts per key and refuse when there are too many."""

import hashlib
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import case, delete, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import AppError
from app.models import RateLimit


@dataclass(frozen=True)
class Limit:
    name: str
    attempts: int
    window: timedelta


def _key(limit: Limit, parts: tuple[str, ...]) -> str:
    # Hashed, so this table is not a list of the emails people tried.
    digest = hashlib.sha256("\n".join(parts).encode()).hexdigest()
    return f"{limit.name}:{digest[:48]}"


async def hit(sessions: async_sessionmaker[AsyncSession], limit: Limit, *parts: str) -> None:
    """Count one attempt. Uses its own transaction, so a failed request still counts."""
    expired = RateLimit.window_start < func.now() - limit.window
    statement = (
        insert(RateLimit)
        .values(key=_key(limit, parts), window_start=func.now(), count=1)
        .on_conflict_do_update(
            index_elements=[RateLimit.key],
            set_={
                "count": case((expired, 1), else_=RateLimit.count + 1),
                "window_start": case((expired, func.now()), else_=RateLimit.window_start),
            },
        )
        .returning(RateLimit.count)
    )
    async with sessions.begin() as session:
        count = (await session.execute(statement)).scalar_one()
    if count > limit.attempts:
        raise AppError(
            "too_many_attempts",
            "Too many attempts. Please wait a while and try again.",
            429,
            headers={"Retry-After": str(int(limit.window.total_seconds()))},
        )


async def reset(sessions: async_sessionmaker[AsyncSession], limit: Limit, *parts: str) -> None:
    async with sessions.begin() as session:
        await session.execute(delete(RateLimit).where(RateLimit.key == _key(limit, parts)))
