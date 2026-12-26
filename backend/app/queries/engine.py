"""From a question to rows: generate, validate, run. Knows nothing about users or storage.

The product and the benchmark both use this class, so the benchmark measures the real path.
"""

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from app.connections.errors import ConnectionProblem
from app.connections.probe import Login
from app.execution.executor import ExecutionFailed, QueryExecutor, ResultSet
from app.llm.base import LlmClient, LlmError, Message
from app.llm.parsing import parse_reply
from app.queries.generation import SqlReply, build_request, correction
from app.schema.document import SchemaDocument
from app.schema.selection import select_tables
from app.sqlguard.validator import SqlRejected, ValidatedQuery, validate

MAX_ATTEMPTS = 2

Stage = Literal["generating", "validating", "executing"]
OnStage = Callable[[Stage, "Outcome"], Awaitable[None]]


@dataclass
class Attempt:
    sql: str
    problem: str | None = None


@dataclass
class Outcome:
    """Everything that happened. Fields fill up as the work goes on."""

    kind: Literal["pending", "answered", "clarification", "refused", "rejected", "failed"] = (
        "pending"
    )
    reply: SqlReply | None = None
    query: ValidatedQuery | None = None
    result: ResultSet | None = None
    attempts: list[Attempt] = field(default_factory=list)
    schema_tables: list[str] = field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    generation_ms: int = 0

    def add_tokens(self, input_tokens: int | None, output_tokens: int | None) -> None:
        if input_tokens is not None:
            self.input_tokens = (self.input_tokens or 0) + input_tokens
        if output_tokens is not None:
            self.output_tokens = (self.output_tokens or 0) + output_tokens

    def fail(self, kind: Literal["rejected", "failed"], code: str, message: str) -> "Outcome":
        self.kind, self.error_code, self.error_message = kind, code, message
        return self


async def _ignore(_stage: Stage, _outcome: Outcome) -> None:
    return None


class QuestionEngine:
    def __init__(self, llm: LlmClient, executor: QueryExecutor, row_limit: int) -> None:
        self._llm = llm
        self._executor = executor
        self._row_limit = row_limit

    async def ask(
        self,
        conversation: list[Message],
        document: SchemaDocument,
        login: Login,
        today: date,
        on_stage: OnStage = _ignore,
    ) -> Outcome:
        outcome = Outcome()
        relevant = select_tables(document, " ".join(message.text for message in conversation))
        outcome.schema_tables = sorted(relevant.names())
        messages = list(conversation)

        for number in range(MAX_ATTEMPTS):
            await on_stage("generating", outcome)
            try:
                reply = await self._generate(outcome, relevant, messages, today)
            except LlmError as error:
                return outcome.fail("failed", error.code, error.message)
            if reply.status == "clarify" and reply.message:
                outcome.kind = "clarification"
                return outcome
            if reply.status != "sql":
                outcome.kind = "refused"
                outcome.error_code = "cannot_answer"
                outcome.error_message = reply.message or "This data cannot answer the question."
                return outcome

            problem = await _validate_and_execute(
                self._executor, self._row_limit, outcome, reply.sql, document, login, on_stage
            )
            if problem is None or number == MAX_ATTEMPTS - 1:
                return outcome
            messages += correction(reply.sql, problem)
        return outcome

    async def _generate(
        self,
        outcome: Outcome,
        document: SchemaDocument,
        messages: list[Message],
        today: date,
    ) -> SqlReply:
        start = time.perf_counter()
        try:
            raw = await self._llm.complete(build_request(document, messages, today))
        finally:
            outcome.generation_ms += round((time.perf_counter() - start) * 1000)
        outcome.add_tokens(raw.input_tokens, raw.output_tokens)
        outcome.reply = parse_reply(raw.text, SqlReply)
        return outcome.reply


async def run_sql(
    executor: QueryExecutor,
    row_limit: int,
    sql: str,
    document: SchemaDocument,
    login: Login,
    on_stage: OnStage = _ignore,
) -> Outcome:
    """Run stored SQL without the model. It is validated again, because schemas change."""
    outcome = Outcome()
    await _validate_and_execute(executor, row_limit, outcome, sql, document, login, on_stage)
    return outcome


async def _validate_and_execute(
    executor: QueryExecutor,
    row_limit: int,
    outcome: Outcome,
    sql: str,
    document: SchemaDocument,
    login: Login,
    on_stage: OnStage,
) -> str | None:
    """Fill in the outcome. Returns a hint when a second try by the model makes sense."""
    attempt = Attempt(sql)
    outcome.attempts.append(attempt)
    outcome.query = None
    await on_stage("validating", outcome)
    try:
        # All permitted tables count here, not only the ones we picked for the prompt.
        outcome.query = validate(sql, document, row_limit)
    except SqlRejected as error:
        attempt.problem = error.code
        outcome.fail("rejected", error.code, error.message)
        return error.message if error.is_mistake else None

    await on_stage("executing", outcome)
    try:
        outcome.result = await executor.run(login, outcome.query)
    except ConnectionProblem as problem:
        outcome.fail("failed", problem.code, problem.message)
        return None
    except ExecutionFailed as failure:
        attempt.problem = failure.code
        outcome.fail("failed", failure.code, failure.message)
        return failure.detail
    outcome.kind = "answered"
    outcome.error_code = outcome.error_message = None
    return None
