"""Answer questions in the background and save every step, so the page can show progress."""

import asyncio
import uuid
from collections.abc import Coroutine
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import audit
from app.answers.charts import recommend_chart
from app.answers.explain import explain
from app.connections.crypto import CredentialVault
from app.connections.errors import ConnectionProblem
from app.connections.service import build_login
from app.core.config import Settings
from app.core.errors import AppError
from app.execution.executor import QueryExecutor
from app.execution.pools import AnalyticsPools
from app.llm.base import LlmClient, Message
from app.models import DatabaseConnection, Query, QueryResult
from app.queries.engine import Outcome, QuestionEngine, Stage, run_sql
from app.schema.document import SchemaDocument
from app.schema.service import is_fresh, latest_snapshot, read_schema, save_snapshot

log = structlog.get_logger("queries")

MAX_RUNNING = 8
MAX_WAITING = 50
MAX_THREAD = 6
FINAL_STATUS = {
    "answered": "succeeded",
    "clarification": "needs_clarification",
    "refused": "cannot_answer",
    "rejected": "rejected",
    "failed": "failed",
}
UNFINISHED = ("queued", "generating", "validating", "executing", "explaining")


class BackgroundTasks:
    """Runs a limited number of jobs at once inside this process."""

    def __init__(self) -> None:
        self._slots = asyncio.Semaphore(MAX_RUNNING)
        self._tasks: set[asyncio.Task[None]] = set()

    def ensure_space(self) -> None:
        if len(self._tasks) >= MAX_RUNNING + MAX_WAITING:
            raise AppError("busy", "The service is busy. Please try again in a minute.", 503)

    def start(self, job: Coroutine[Any, Any, None]) -> None:
        async def run() -> None:
            async with self._slots:
                await job

        task = asyncio.create_task(run())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def close(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)


class QueryRunner:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        settings: Settings,
        vault: CredentialVault,
        llm: LlmClient | None,
        pools: AnalyticsPools,
    ) -> None:
        self.llm = llm
        self.tasks = BackgroundTasks()
        self.executor = QueryExecutor(pools, settings)
        self._sessions = sessions
        self._settings = settings
        self._vault = vault

    def submit(self, query_id: uuid.UUID, sql: str | None = None) -> None:
        """Start work on a saved Query row. With `sql`, the model is not asked again."""
        self.tasks.start(self._process(query_id, sql))

    async def _process(self, query_id: uuid.UUID, sql: str | None) -> None:
        try:
            await self._answer(query_id, sql)
        except ConnectionProblem as problem:
            await self._set(query_id, **_failure("failed", problem.code, problem.message))
        except Exception:
            log.exception("query_crashed", query_id=str(query_id))
            await self._set(
                query_id,
                **_failure("failed", "internal_error", "Something went wrong. Please try again."),
            )

    async def _set(self, query_id: uuid.UUID, **values: Any) -> None:
        async with self._sessions.begin() as session:
            await session.execute(update(Query).where(Query.id == query_id).values(**values))

    async def _answer(self, query_id: uuid.UUID, sql: str | None) -> None:
        async with self._sessions() as session:
            query = await session.get_one(Query, query_id)
            connection = await session.scalar(
                select(DatabaseConnection).where(
                    DatabaseConnection.id == query.connection_id,
                    DatabaseConnection.workspace_id == query.workspace_id,
                )
            )
            thread = await _thread(session, query)
        if connection is None:
            message = "The database connection was deleted."
            await self._set(query_id, **_failure("failed", "connection_deleted", message))
            return

        login = await build_login(connection, self._settings, self._vault)
        document = await self._document(connection)

        async def on_stage(stage: Stage, outcome: Outcome) -> None:
            await self._set(query_id, status=stage, **_generated(outcome))

        limit = self._settings.max_result_rows
        if sql is not None:
            outcome = await run_sql(self.executor, limit, sql, document, login, on_stage)
        elif self.llm is None:
            raise RuntimeError("a question was accepted without an AI provider")
        else:
            today = connection.reference_date or datetime.now(UTC).date()
            engine = QuestionEngine(self.llm, self.executor, limit)
            outcome = await engine.ask(thread, document, login, today, on_stage)

        await self._save(query, outcome, asked_model=sql is None)
        if outcome.result is not None:
            await self._explain(query, connection, outcome, thread)

    async def _document(self, connection: DatabaseConnection) -> SchemaDocument:
        async with self._sessions() as session:
            snapshot = await latest_snapshot(session, connection.workspace_id, connection.id)
        if snapshot is not None and is_fresh(snapshot):
            document = SchemaDocument.model_validate(snapshot.document)
        else:
            login = await build_login(connection, self._settings, self._vault)
            document = await read_schema(login, connection.allowed_schemas)
            async with self._sessions.begin() as session:
                await save_snapshot(session, connection, document)
        return document.without(connection.excluded_tables)

    async def _save(self, query: Query, outcome: Outcome, asked_model: bool) -> None:
        """Store the outcome and the rows. The answer text follows in a second step."""
        now = datetime.now(UTC)
        result = outcome.result
        values: dict[str, Any] = {
            **_generated(outcome),
            "status": "explaining" if result else FINAL_STATUS[outcome.kind],
            "error_code": outcome.error_code,
            "error_message": outcome.error_message,
            "completed_at": None if result else now,
        }
        if asked_model and self.llm is not None:
            values |= {
                "llm_provider": self.llm.provider,
                "llm_model": self.llm.model,
                "generation_ms": outcome.generation_ms,
                "input_tokens": outcome.input_tokens,
                "output_tokens": outcome.output_tokens,
            }
        async with self._sessions.begin() as session:
            if result is not None:
                chart = recommend_chart(result.columns, result.rows)
                values |= {
                    "row_count": len(result.rows),
                    "is_truncated": result.is_truncated,
                    "execution_ms": result.duration_ms,
                    "chart": chart.model_dump() if chart else None,
                }
                session.add(
                    QueryResult(
                        query_id=query.id,
                        workspace_id=query.workspace_id,
                        columns=result.columns,
                        rows=result.rows,
                        byte_size=result.byte_size,
                        expires_at=now + timedelta(days=self._settings.result_retention_days),
                    )
                )
                # A query that ran proves that the connection works.
                await session.execute(
                    update(DatabaseConnection)
                    .where(DatabaseConnection.id == query.connection_id)
                    .where(DatabaseConnection.status != "ok")
                    .values(status="ok", last_checked_at=now)
                )
            await session.execute(update(Query).where(Query.id == query.id).values(**values))
            self._audit(session, query, outcome, asked_model)

    async def _explain(
        self,
        query: Query,
        connection: DatabaseConnection,
        outcome: Outcome,
        thread: list[Message],
    ) -> None:
        assert outcome.result is not None  # noqa: S101 - checked by the caller
        question = "\n".join(message.text for message in thread if message.role == "user")
        reply = outcome.reply.explanation if outcome.reply else query.sql_explanation
        answer, usage = await explain(
            self.llm,
            question=question,
            sql_explanation=reply or "",
            result=outcome.result,
            may_share=connection.share_results_with_llm,
        )
        if usage is not None:
            outcome.add_tokens(usage.input_tokens, usage.output_tokens)
        await self._set(
            query.id,
            status="succeeded",
            answer=answer.model_dump(),
            input_tokens=outcome.input_tokens,
            output_tokens=outcome.output_tokens,
            completed_at=datetime.now(UTC),
        )

    def _audit(
        self, session: AsyncSession, query: Query, outcome: Outcome, asked_model: bool
    ) -> None:
        """Codes and counts only. SQL can hold customer data, so it stays out of the log."""

        def event(action: str, is_ok: bool, **details: Any) -> None:
            audit.record(
                session,
                action,
                "success" if is_ok else "failure",
                user_id=query.user_id,
                workspace_id=query.workspace_id,
                resource=("query", query.id),
                **details,
            )

        code = {"reason": outcome.error_code} if outcome.error_code else {}
        if asked_model:
            event("query.generate", outcome.reply is not None, **({} if outcome.reply else code))
        if outcome.attempts:
            rejected = outcome.query is None
            event("sql.validate", not rejected, **(code if rejected else {}))
        if outcome.query is not None:
            rows = {"rows": len(outcome.result.rows)} if outcome.result else code
            event("query.execute", outcome.result is not None, **rows)


def _failure(status: str, code: str, message: str) -> dict[str, Any]:
    return {
        "status": status,
        "error_code": code,
        "error_message": message,
        "completed_at": datetime.now(UTC),
    }


def _generated(outcome: Outcome) -> dict[str, Any]:
    """The columns that are known so far."""
    values: dict[str, Any] = {}
    if outcome.reply is not None:
        values |= {
            "sql_explanation": outcome.reply.explanation or None,
            "assumptions": outcome.reply.assumptions,
        }
        if outcome.kind == "clarification":
            values["clarification_question"] = outcome.reply.message
    if outcome.attempts:
        rejected = outcome.kind == "rejected"
        passed = "passed" if outcome.query else "rejected" if rejected else "pending"
        values |= {
            "generated_sql": outcome.attempts[-1].sql,
            "validation_status": passed,
            "executed_sql": outcome.query.sql if outcome.query else None,
            "relevant_tables": list(outcome.query.tables) if outcome.query else [],
        }
    return values


async def _thread(session: AsyncSession, query: Query) -> list[Message]:
    """The conversation so far: questions, our questions back, replies and follow-ups."""
    steps: list[Query] = [query]
    while steps[-1].origin in ("reply", "follow_up") and len(steps) <= MAX_THREAD:
        parent = await session.scalar(
            select(Query).where(
                Query.id == steps[-1].parent_query_id, Query.workspace_id == query.workspace_id
            )
        )
        if parent is None:
            break
        steps.append(parent)

    first, *later = reversed(steps)
    messages = [Message("user", first.question)]
    previous = first
    for step in later:
        if step.origin == "reply":
            messages.append(Message("assistant", previous.clarification_question or ""))
            messages.append(Message("user", step.reply or ""))
        else:
            messages.append(Message("assistant", previous.generated_sql or ""))
            messages.append(Message("user", step.question))
        previous = step
    return messages


async def fail_unfinished(sessions: async_sessionmaker[AsyncSession]) -> int:
    """After a restart nobody is working on these rows any more. Assumes one API process."""
    async with sessions.begin() as session:
        rows = await session.execute(
            update(Query)
            .where(Query.status.in_(UNFINISHED))
            .values(**_failure("failed", "interrupted", "The server restarted. Please ask again."))
            .returning(Query.id)
        )
        return len(rows.all())
