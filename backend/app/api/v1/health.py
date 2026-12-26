"""Health checks. `live` = process is up. `ready` = it can serve requests."""

import asyncio
from typing import Literal

import structlog
from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.db.migrations import head_revision
from app.db.session import Databases

router = APIRouter(prefix="/health", tags=["health"])
log = structlog.get_logger("health")

CHECK_TIMEOUT_SECONDS = 6


class LiveResponse(BaseModel):
    status: Literal["ok"] = "ok"


class ReadyResponse(BaseModel):
    status: Literal["ok", "unavailable"]
    app_database: Literal["ok", "unavailable"]
    migrations: Literal["current", "outdated", "unknown"]
    demo_database: Literal["ok", "unavailable"]


async def _scalar(engine: AsyncEngine, name: str, sql: str) -> object | None:
    """Return one value, or None if the check failed. The reason goes to logs only."""
    try:
        async with asyncio.timeout(CHECK_TIMEOUT_SECONDS), engine.connect() as conn:
            return (await conn.execute(text(sql))).scalar()
    except Exception as exc:
        log.warning("health_check_failed", check=name, error_type=type(exc).__name__)
        return None


@router.get("/live")
async def live() -> LiveResponse:
    return LiveResponse()


@router.get("/ready", responses={503: {"model": ReadyResponse}})
async def ready(request: Request, response: Response) -> ReadyResponse:
    databases: Databases = request.app.state.databases
    app_ok, revision, demo_ok = await asyncio.gather(
        _scalar(databases.app, "app_database", "SELECT 1"),
        _scalar(databases.app, "migrations", "SELECT version_num FROM alembic_version"),
        _scalar(databases.demo, "demo_database", "SELECT 1 FROM shop.orders LIMIT 1"),
    )
    if app_ok is None:
        migrations: Literal["current", "outdated", "unknown"] = "unknown"
    else:
        migrations = "current" if revision == head_revision() else "outdated"

    # The demo database is optional, so losing it does not take the API down.
    is_ready = migrations == "current"
    if not is_ready:
        response.status_code = 503
    return ReadyResponse(
        status="ok" if is_ready else "unavailable",
        app_database="ok" if app_ok is not None else "unavailable",
        migrations=migrations,
        demo_database="ok" if demo_ok is not None else "unavailable",
    )
