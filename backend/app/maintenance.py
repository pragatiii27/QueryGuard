"""Delete what we no longer need: expired rows, old counters and old login tokens."""

import asyncio
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import QueryResult, RateLimit, RefreshToken

log = structlog.get_logger("maintenance")
INTERVAL_SECONDS = 3_600


async def clean_up(sessions: async_sessionmaker[AsyncSession]) -> dict[str, int]:
    now = datetime.now(UTC)
    jobs = {
        "query_results": delete(QueryResult)
        .where(QueryResult.expires_at <= now)
        .returning(QueryResult.query_id),
        "rate_limits": delete(RateLimit)
        .where(RateLimit.window_start < now - timedelta(days=2))
        .returning(RateLimit.key),
        "refresh_tokens": delete(RefreshToken)
        .where(RefreshToken.expires_at <= now)
        .returning(RefreshToken.id),
    }
    removed = {}
    async with sessions.begin() as session:
        for name, statement in jobs.items():
            removed[name] = len((await session.execute(statement)).all())
    return removed


async def run_forever(sessions: async_sessionmaker[AsyncSession]) -> None:
    while True:
        try:
            log.info("cleaned_up", **await clean_up(sessions))
        except Exception as error:
            # The database may be down for a moment. The next round tries again.
            log.warning("clean_up_failed", error_type=type(error).__name__)
        await asyncio.sleep(INTERVAL_SECONDS)
