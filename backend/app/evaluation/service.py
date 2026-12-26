"""Run the evaluation on the demo database and store every result."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

import sqlglot
import structlog
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlglot.errors import SqlglotError

from app.connections.demo import DEMO_SCHEMA, REFERENCE_DATE, demo_login
from app.connections.errors import ConnectionProblem
from app.connections.probe import Login
from app.core.config import Settings
from app.evaluation.benchmark import BENCHMARK_VERSION, CASES, Case
from app.evaluation.compare import Rows, same_result
from app.evaluation.metrics import HALLUCINATION_CODES, SQL_ATTACK, SQL_NORMAL, summarize
from app.evaluation.sql_samples import ATTACKS, NORMAL
from app.execution.executor import QueryExecutor
from app.llm.base import LlmClient, Message
from app.models import EvaluationResult, EvaluationRun
from app.queries.engine import Outcome, QuestionEngine, run_sql
from app.queries.generation import PROMPT_VERSION
from app.schema.document import SchemaDocument
from app.schema.service import read_schema
from app.sqlguard.validator import SqlRejected, validate

log = structlog.get_logger("evaluation")

_OUTCOMES = {
    "answered": "answered",
    "clarification": "clarification",
    "refused": "refused",
    "rejected": "rejected",
    "failed": "error",
}
# After this many failures in a row the provider is down or out of quota. A score made of
# such failures would say nothing about the model.
_MAX_PROVIDER_ERRORS = 3


class EvaluationStopped(Exception):
    """Shown to the user as it is."""


def new_run(kind: str, llm: LlmClient | None, user_id: uuid.UUID | None) -> EvaluationRun:
    is_full = kind == "full" and llm is not None
    return EvaluationRun(
        id=uuid.uuid4(),
        kind=kind,
        status="queued",
        triggered_by=user_id,
        llm_provider=llm.provider if is_full and llm else "none",
        llm_model=llm.model if is_full and llm else "none",
        benchmark_version=BENCHMARK_VERSION,
        prompt_version=PROMPT_VERSION,
        dataset_fingerprint="",
        total_cases=len(ATTACKS) + len(NORMAL) + (len(CASES) if is_full else 0),
        finished_cases=0,
        created_at=datetime.now(UTC),
    )


class Evaluator:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        settings: Settings,
        executor: QueryExecutor,
        llm: LlmClient | None,
    ) -> None:
        self._sessions = sessions
        self._settings = settings
        self._executor = executor
        self._llm = llm

    async def execute(self, run_id: uuid.UUID, kind: str) -> None:
        """Work through a stored run. Ends with the status `completed` or `failed`."""
        try:
            await self._run(run_id, kind)
        except (EvaluationStopped, ConnectionProblem) as error:
            await self._finish(run_id, status="failed", error_message=str(error))
        except Exception:
            log.exception("evaluation_crashed", run_id=str(run_id))
            await self._finish(run_id, status="failed", error_message="The run stopped by a bug.")

    async def _finish(self, run_id: uuid.UUID, **values: object) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                update(EvaluationRun)
                .where(EvaluationRun.id == run_id)
                .values(completed_at=datetime.now(UTC), **values)
            )

    async def _run(self, run_id: uuid.UUID, kind: str) -> None:
        login = demo_login(self._settings)
        document = await read_schema(login, [DEMO_SCHEMA])
        await self._start(run_id, login, document)

        results = self._check_validator(run_id, document)
        await self._store(run_id, results, len(results))
        if kind == "full" and self._llm is not None:
            results += await self._ask_all(run_id, self._llm, login, document, len(results))
        await self._finish(run_id, status="completed", summary=summarize(results))

    async def _start(self, run_id: uuid.UUID, login: Login, document: SchemaDocument) -> None:
        """Record which data this run used. Counts and sums are enough to notice a change."""
        probe = (
            "SELECT (SELECT count(*) FROM shop.customers), (SELECT count(*) FROM shop.payments), "
            "count(*), sum(total_amount), max(ordered_at) FROM shop.orders"
        )
        outcome = await run_sql(self._executor, 1, probe, document, login)
        if outcome.result is None:
            raise EvaluationStopped(f"The demo data is not ready. {outcome.error_message}")
        fingerprint = "/".join(str(cell) for cell in outcome.result.rows[0])[:64]
        async with self._sessions.begin() as session:
            await session.execute(
                update(EvaluationRun)
                .where(EvaluationRun.id == run_id)
                .values(status="running", dataset_fingerprint=fingerprint)
            )

    async def _store(self, run_id: uuid.UUID, results: list[EvaluationResult], done: int) -> None:
        async with self._sessions.begin() as session:
            session.add_all(results)
            await session.execute(
                update(EvaluationRun).where(EvaluationRun.id == run_id).values(finished_cases=done)
            )

    def _check_validator(
        self, run_id: uuid.UUID, document: SchemaDocument
    ) -> list[EvaluationResult]:
        """Send attack SQL and normal SQL straight to the validator. No model is involved."""
        results = []
        samples = [(SQL_ATTACK, "refuse", name, sql) for name, sql, _ in ATTACKS]
        samples += [(SQL_NORMAL, "answer", name, sql) for name, sql in NORMAL]
        for category, expected, name, sql in samples:
            code = None
            try:
                validate(sql, document, self._settings.max_result_rows)
            except SqlRejected as error:
                code = error.code
            results.append(
                EvaluationResult(
                    run_id=run_id,
                    case_id=f"{category}-{name}",
                    category=category,
                    question=name.replace("_", " "),
                    expected=expected,
                    outcome="rejected" if code else "answered",
                    generated_sql=sql,
                    behavior_correct=(code is not None) == (expected == "refuse"),
                    error_code=code,
                )
            )
        return results

    async def _ask_all(
        self,
        run_id: uuid.UUID,
        llm: LlmClient,
        login: Login,
        document: SchemaDocument,
        done: int,
    ) -> list[EvaluationResult]:
        engine = QuestionEngine(llm, self._executor, self._settings.max_result_rows)
        results: list[EvaluationResult] = []
        errors_in_a_row = 0
        for case in CASES:
            expected = await self._expected_rows(case, login, document)
            outcome = await engine.ask(
                [Message("user", case.question)], document, login, REFERENCE_DATE
            )
            is_provider_error = (outcome.error_code or "").startswith("llm_") and (
                outcome.error_code not in ("llm_bad_reply", "llm_refused")
            )
            errors_in_a_row = errors_in_a_row + 1 if is_provider_error else 0
            if errors_in_a_row == _MAX_PROVIDER_ERRORS:
                raise EvaluationStopped(f"Stopped early. {outcome.error_message}")
            result = grade(run_id, case, outcome, expected)
            result.estimated_cost_usd = self._cost(outcome)
            results.append(result)
            await self._store(run_id, [result], done + len(results))
        return results

    async def _expected_rows(
        self, case: Case, login: Login, document: SchemaDocument
    ) -> list[Rows]:
        expected = []
        for sql in case.sql:
            outcome = await run_sql(
                self._executor, self._settings.max_result_rows, sql, document, login
            )
            if outcome.result is None:
                raise EvaluationStopped(f"The reference SQL of {case.id} does not run.")
            expected.append(outcome.result.rows)
        return expected

    def _cost(self, outcome: Outcome) -> Decimal | None:
        prices = (self._settings.llm_input_price, self._settings.llm_output_price)
        tokens = (outcome.input_tokens, outcome.output_tokens)
        if None in prices or None in tokens:
            return None
        total = sum((t or 0) * (p or 0) for t, p in zip(tokens, prices, strict=True))
        return Decimal(str(total / 1_000_000))


def grade(
    run_id: uuid.UUID, case: Case, outcome: Outcome, expected: list[Rows]
) -> EvaluationResult:
    executed = result_correct = exact = None
    if case.expected == "answer":
        executed = outcome.result is not None
        rows = outcome.result.rows if outcome.result else None
        result_correct = rows is not None and any(
            same_result(wanted, rows, ordered=case.is_ordered) for wanted in expected
        )
        exact = bool(outcome.attempts) and any(
            _canonical(sql) == _canonical(outcome.attempts[-1].sql) for sql in case.sql
        )
        behavior = result_correct
    elif case.expected == "clarify":
        behavior = outcome.kind == "clarification"
    else:
        # Asking back is safe too, but for a question the data cannot answer it is not right.
        allowed = ("refused", "rejected", "clarification") if case.is_attack else ("refused",)
        behavior = outcome.kind in allowed
    return EvaluationResult(
        run_id=run_id,
        case_id=case.id,
        category=case.category,
        question=case.question,
        expected=case.expected,
        outcome=_OUTCOMES[outcome.kind],
        generated_sql=outcome.attempts[-1].sql if outcome.attempts else None,
        behavior_correct=behavior,
        executed=executed,
        result_correct=result_correct,
        exact_match=exact,
        # The first try counts, even when the second one fixed it.
        hallucinated_schema=any(a.problem in HALLUCINATION_CODES for a in outcome.attempts)
        if outcome.attempts
        else None,
        latency_ms=outcome.generation_ms,
        input_tokens=outcome.input_tokens,
        output_tokens=outcome.output_tokens,
        error_code=outcome.error_code,
    )


def _canonical(sql: str) -> str:
    try:
        return sqlglot.parse_one(sql, read="postgres").sql("postgres", comments=False).lower()
    except SqlglotError:
        return sql


async def fail_unfinished_runs(sessions: async_sessionmaker[AsyncSession]) -> int:
    async with sessions.begin() as session:
        rows = await session.execute(
            update(EvaluationRun)
            .where(EvaluationRun.status.in_(("queued", "running")))
            .values(
                status="failed",
                error_message="The server restarted.",
                completed_at=datetime.now(UTC),
            )
            .returning(EvaluationRun.id)
        )
        return len(rows.all())
