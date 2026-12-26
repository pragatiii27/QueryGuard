"""Start evaluation runs and read their results. They use the demo data only."""

import uuid
from datetime import datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select

from app import audit
from app.api.dependencies import CurrentUser, SessionDep, SessionsDep, SettingsDep
from app.api.schemas import Page, Paging
from app.core.errors import AppError
from app.core.rate_limit import Limit, hit
from app.evaluation.service import Evaluator, new_run
from app.llm.base import MESSAGES
from app.models import EvaluationResult, EvaluationRun
from app.queries.routes import RunnerDep

router = APIRouter(prefix="/evaluations", tags=["evaluations"])
_START = Limit("evaluation-start", 10, timedelta(hours=1))


class RunRequest(BaseModel):
    kind: Literal["full", "safety"] = "full"


class RunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    status: str
    llm_provider: str
    llm_model: str
    benchmark_version: str
    prompt_version: str
    dataset_fingerprint: str
    total_cases: int
    finished_cases: int
    error_message: str | None
    # None until the run is complete. A single None inside means "not measured".
    summary: dict[str, Any] | None
    created_at: datetime
    completed_at: datetime | None


class CaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    case_id: str
    category: str
    question: str
    expected: str
    outcome: str
    generated_sql: str | None
    behavior_correct: bool | None
    latency_ms: int | None
    error_code: str | None


class RunDetail(RunResponse):
    results: list[CaseResponse]


@router.get("")
async def list_runs(_user: CurrentUser, session: SessionDep, paging: Paging) -> Page[RunResponse]:
    total = await session.scalar(select(func.count(EvaluationRun.id)))
    rows = await session.scalars(
        select(EvaluationRun)
        .order_by(EvaluationRun.created_at.desc())
        .limit(paging.limit)
        .offset(paging.offset)
    )
    items = [RunResponse.model_validate(row) for row in rows]
    return Page(items=items, total=total or 0, **paging.model_dump())


@router.post("/run", status_code=202)
async def start_run(
    body: RunRequest,
    user: CurrentUser,
    session: SessionDep,
    sessions: SessionsDep,
    settings: SettingsDep,
    runner: RunnerDep,
) -> RunResponse:
    """Starts in the background. Poll GET /evaluations/{id} for progress."""
    if not settings.allow_ui_evaluations:
        raise AppError("evaluations_off", "Runs can only be started from the command line.", 403)
    if body.kind == "full" and runner.llm is None:
        raise AppError("llm_not_configured", MESSAGES["llm_not_configured"], 409)
    await hit(sessions, _START, str(user.id))
    active = await session.scalar(
        select(EvaluationRun.id).where(EvaluationRun.status.in_(("queued", "running"))).limit(1)
    )
    if active is not None:
        raise AppError("already_running", "Another evaluation is still running.", 409)
    run = new_run(body.kind, runner.llm, user.id)
    session.add(run)
    audit.record(
        session, "evaluation.start", user_id=user.id, resource=("evaluation", run.id), kind=run.kind
    )
    await session.commit()
    evaluator = Evaluator(sessions, settings, runner.executor, runner.llm)
    runner.tasks.start(evaluator.execute(run.id, run.kind))
    return RunResponse.model_validate(run)


@router.get("/{run_id}")
async def get_run(run_id: uuid.UUID, _user: CurrentUser, session: SessionDep) -> RunDetail:
    run = await session.get(EvaluationRun, run_id)
    if run is None:
        raise AppError("run_not_found", "Evaluation run not found.", 404)
    rows = await session.scalars(
        select(EvaluationResult)
        .where(EvaluationResult.run_id == run_id)
        .order_by(EvaluationResult.created_at, EvaluationResult.case_id)
    )
    return RunDetail(
        **RunResponse.model_validate(run).model_dump(),
        results=[CaseResponse.model_validate(row) for row in rows],
    )
