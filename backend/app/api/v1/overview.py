"""Numbers for the dashboard, and the state of the AI provider."""

import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.dependencies import AccessDep, CurrentUser, SessionDep, SessionsDep, SettingsDep
from app.core.errors import AppError
from app.core.rate_limit import Limit, hit
from app.llm.base import MESSAGES, LlmError, LlmRequest, Message
from app.llm.parsing import closed_object
from app.llm.providers import missing_settings
from app.models import AuditEvent, DatabaseConnection, Query, SavedQuery, User
from app.queries.routes import QuerySummary, RunnerDep

router = APIRouter(tags=["overview"])
_LLM_TEST = Limit("llm-test", 10, timedelta(minutes=10))


class Activity(BaseModel):
    id: uuid.UUID
    action: str
    outcome: str
    user_name: str | None
    created_at: datetime


class DashboardResponse(BaseModel):
    connections: int
    working_connections: int
    saved_queries: int
    queries_by_status: dict[str, int]
    recent_queries: list[QuerySummary]
    recent_activity: list[Activity]


class LlmStatus(BaseModel):
    is_configured: bool
    provider: str | None
    model: str | None
    missing_settings: list[str]


class LlmTestResponse(BaseModel):
    is_ok: bool
    message: str


@router.get("/dashboard")
async def dashboard(access: AccessDep, session: SessionDep) -> DashboardResponse:
    workspace_id = access.workspace.id
    statuses = await session.execute(
        select(Query.status, func.count())
        .where(Query.workspace_id == workspace_id)
        .group_by(Query.status)
    )
    connection_states = await session.execute(
        select(DatabaseConnection.status, func.count())
        .where(DatabaseConnection.workspace_id == workspace_id)
        .group_by(DatabaseConnection.status)
    )
    states: dict[str, int] = {status: count for status, count in connection_states}
    saved = await session.scalar(
        select(func.count(SavedQuery.id)).where(SavedQuery.workspace_id == workspace_id)
    )
    recent = await session.scalars(
        select(Query)
        .where(Query.workspace_id == workspace_id)
        .order_by(Query.created_at.desc())
        .limit(6)
    )
    activity = await session.execute(
        select(AuditEvent, User.display_name)
        .outerjoin(User, User.id == AuditEvent.user_id)
        .where(AuditEvent.workspace_id == workspace_id)
        .order_by(AuditEvent.created_at.desc())
        .limit(8)
    )
    return DashboardResponse(
        connections=sum(states.values()),
        working_connections=states.get("ok", 0),
        saved_queries=saved or 0,
        queries_by_status={status: count for status, count in statuses},
        recent_queries=[QuerySummary.model_validate(query) for query in recent],
        recent_activity=[
            Activity(
                id=event.id,
                action=event.action,
                outcome=event.outcome,
                user_name=name,
                created_at=event.created_at,
            )
            for event, name in activity
        ],
    )


@router.get("/llm/status")
async def llm_status(_user: CurrentUser, settings: SettingsDep, runner: RunnerDep) -> LlmStatus:
    """Never returns the key, not even a part of it."""
    return LlmStatus(
        is_configured=runner.llm is not None,
        provider=runner.llm.provider if runner.llm else settings.llm_provider,
        model=runner.llm.model if runner.llm else settings.llm_model,
        missing_settings=[] if runner.llm else missing_settings(settings),
    )


@router.post("/llm/test")
async def llm_test(user: CurrentUser, sessions: SessionsDep, runner: RunnerDep) -> LlmTestResponse:
    """Send one tiny request to the provider."""
    if runner.llm is None:
        raise AppError("llm_not_configured", MESSAGES["llm_not_configured"], 409)
    await hit(sessions, _LLM_TEST, str(user.id))
    request = LlmRequest(
        system="Reply with the JSON that was asked for.",
        messages=[Message("user", 'Set "ok" to true.')],
        schema_name="check",
        schema=closed_object(ok={"type": "boolean"}),
        max_tokens=1_000,
    )
    try:
        await runner.llm.complete(request)
    except LlmError as error:
        return LlmTestResponse(is_ok=False, message=error.message)
    return LlmTestResponse(is_ok=True, message="The AI provider answered.")
