"""Ask questions, look at history, and keep useful queries."""

import uuid
from datetime import datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request
from fastapi import Query as Param
from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from app.answers.charts import Chart
from app.answers.explain import Answer
from app.api.dependencies import AccessDep, SessionDep, SessionsDep
from app.api.schemas import Page, Paging
from app.core.errors import AppError
from app.core.rate_limit import Limit, hit
from app.llm.base import MESSAGES
from app.models import Query, QueryResult
from app.queries import service
from app.queries.runner import QueryRunner
from app.sqlguard.reading import SafetyCheck, SqlPart, read_sql, safety_checks

router = APIRouter(prefix="/queries", tags=["queries"])
saved_router = APIRouter(prefix="/saved-queries", tags=["saved queries"])

_ASK_USER = Limit("ask-user", 30, timedelta(minutes=10))
# Protects the AI budget when many people share a workspace.
_ASK_WORKSPACE = Limit("ask-workspace", 500, timedelta(days=1))
_RUN = Limit("run-user", 60, timedelta(minutes=10))

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2_000)]
SavedName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Status = Literal[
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
]


class AskRequest(BaseModel):
    """A new question, a reply to our question, or a follow-up to an answer."""

    question: Text
    connection_id: uuid.UUID | None = None
    reply_to: uuid.UUID | None = None
    follow_up_to: uuid.UUID | None = None

    @model_validator(mode="after")
    def _one_target(self) -> "AskRequest":
        targets = (self.connection_id, self.reply_to, self.follow_up_to)
        if sum(target is not None for target in targets) != 1:
            raise ValueError("Send exactly one of connection_id, reply_to and follow_up_to")
        return self


class SaveRequest(BaseModel):
    name: SavedName | None = None


class SavedQueryCreate(BaseModel):
    query_id: uuid.UUID
    name: SavedName


class SavedQueryUpdate(BaseModel):
    name: SavedName


class QuerySummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    connection_id: uuid.UUID | None
    origin: str
    question: str
    status: Status
    row_count: int | None
    execution_ms: int | None
    created_at: datetime


class ResultResponse(BaseModel):
    columns: list[dict[str, str]]
    rows: list[list[Any]]
    expires_at: datetime


class EarlierQuestion(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    question: str


class QueryDetail(QuerySummary):
    reply: str | None
    parent_query_id: uuid.UUID | None
    validation_status: str
    generated_sql: str | None
    executed_sql: str | None
    sql_explanation: str | None
    relevant_tables: list[str]
    assumptions: list[str]
    clarification_question: str | None
    answer: Answer | None
    chart: Chart | None
    error_code: str | None
    error_message: str | None
    is_truncated: bool | None
    generation_ms: int | None
    llm_provider: str | None
    llm_model: str | None
    input_tokens: int | None
    output_tokens: int | None
    completed_at: datetime | None
    # None while the query runs, and again after the rows have expired.
    result: ResultResponse | None = None
    # Read from the SQL that ran, so these are facts and not claims by the model.
    sql_parts: list[SqlPart] = []
    safety_checks: list[SafetyCheck] = []
    earlier_questions: list[EarlierQuestion] = []

    @classmethod
    def build(
        cls, query: Query, result: QueryResult | None, earlier: list[Query] | None = None
    ) -> "QueryDetail":
        computed = {"result", "sql_parts", "safety_checks", "earlier_questions"}
        detail = cls.model_validate(
            {name: getattr(query, name) for name in cls.model_fields if name not in computed}
        )
        if query.executed_sql:
            detail.sql_parts = read_sql(query.executed_sql, query.generated_sql)
            detail.safety_checks = safety_checks(
                query.executed_sql, query.generated_sql, query.relevant_tables
            )
        detail.earlier_questions = [EarlierQuestion.model_validate(q) for q in earlier or []]
        if result is not None:
            detail.result = ResultResponse(
                columns=result.columns, rows=result.rows, expires_at=result.expires_at
            )
        return detail


class SavedQueryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    connection_id: uuid.UUID
    name: str
    question: str
    sql: str
    created_at: datetime


def get_runner(request: Request) -> QueryRunner:
    runner: QueryRunner = request.app.state.runner
    return runner


RunnerDep = Annotated[QueryRunner, Depends(get_runner)]


@router.post("/ask", status_code=202)
async def ask(
    body: AskRequest,
    access: AccessDep,
    session: SessionDep,
    sessions: SessionsDep,
    runner: RunnerDep,
) -> QueryDetail:
    """Start answering. Poll GET /queries/{id} until the status is final."""
    if runner.llm is None:
        raise AppError("llm_not_configured", MESSAGES["llm_not_configured"], 409)
    await hit(sessions, _ASK_USER, str(access.user.id))
    await hit(sessions, _ASK_WORKSPACE, str(access.workspace.id))
    runner.tasks.ensure_space()
    if body.reply_to is not None:
        query = await service.reply(session, access, query_id=body.reply_to, text=body.question)
    elif body.follow_up_to is not None:
        query = await service.follow_up(
            session, access, query_id=body.follow_up_to, text=body.question
        )
    else:
        assert body.connection_id is not None  # noqa: S101 - checked by the request model
        query = await service.ask(
            session, access, question=body.question, connection_id=body.connection_id
        )
    runner.submit(query.id)
    return QueryDetail.build(query, None)


@router.get("")
async def list_queries(
    access: AccessDep,
    session: SessionDep,
    paging: Paging,
    search: Annotated[str | None, Param(max_length=200)] = None,
    status: Status | None = None,
    connection_id: uuid.UUID | None = None,
) -> Page[QuerySummary]:
    rows, total = await service.list_queries(
        session,
        access,
        search=search,
        status=status,
        connection_id=connection_id,
        limit=paging.limit,
        offset=paging.offset,
    )
    items = [QuerySummary.model_validate(row) for row in rows]
    return Page(items=items, total=total, **paging.model_dump())


@router.get("/{query_id}")
async def get_query(query_id: uuid.UUID, access: AccessDep, session: SessionDep) -> QueryDetail:
    query = await service.get_query(session, access, query_id)
    earlier = await service.earlier_questions(session, query)
    return QueryDetail.build(query, await service.get_result(session, query), earlier)


@router.post("/{query_id}/rerun", status_code=202)
async def rerun(
    query_id: uuid.UUID,
    access: AccessDep,
    session: SessionDep,
    sessions: SessionsDep,
    runner: RunnerDep,
) -> QueryDetail:
    """Run the same SQL again. It is checked again first."""
    await hit(sessions, _RUN, str(access.user.id))
    runner.tasks.ensure_space()
    query, sql = await service.rerun(session, access, query_id)
    runner.submit(query.id, sql)
    return QueryDetail.build(query, None)


@router.post("/{query_id}/save", status_code=201)
async def save(
    query_id: uuid.UUID, body: SaveRequest, access: AccessDep, session: SessionDep
) -> SavedQueryResponse:
    saved = await service.save(session, access, query_id, body.name)
    return SavedQueryResponse.model_validate(saved)


@saved_router.get("")
async def list_saved(
    access: AccessDep, session: SessionDep, paging: Paging
) -> Page[SavedQueryResponse]:
    rows, total = await service.list_saved(session, access, paging.limit, paging.offset)
    items = [SavedQueryResponse.model_validate(row) for row in rows]
    return Page(items=items, total=total, **paging.model_dump())


@saved_router.post("", status_code=201)
async def create_saved(
    body: SavedQueryCreate, access: AccessDep, session: SessionDep
) -> SavedQueryResponse:
    """Takes the ID of a finished query. Raw SQL is not accepted anywhere in this API."""
    saved = await service.save(session, access, body.query_id, body.name)
    return SavedQueryResponse.model_validate(saved)


@saved_router.patch("/{saved_id}")
async def rename_saved(
    saved_id: uuid.UUID, body: SavedQueryUpdate, access: AccessDep, session: SessionDep
) -> SavedQueryResponse:
    saved = await service.rename_saved(session, access, saved_id, body.name)
    return SavedQueryResponse.model_validate(saved)


@saved_router.delete("/{saved_id}", status_code=204)
async def delete_saved(saved_id: uuid.UUID, access: AccessDep, session: SessionDep) -> None:
    await service.delete_saved(session, access, saved_id)


@saved_router.post("/{saved_id}/run", status_code=202)
async def run_saved(
    saved_id: uuid.UUID,
    access: AccessDep,
    session: SessionDep,
    sessions: SessionsDep,
    runner: RunnerDep,
) -> QueryDetail:
    await hit(sessions, _RUN, str(access.user.id))
    runner.tasks.ensure_space()
    query, sql = await service.run_saved(session, access, saved_id)
    runner.submit(query.id, sql)
    return QueryDetail.build(query, None)
