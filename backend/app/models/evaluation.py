"""Benchmark runs. They only touch the demo dataset, so no workspace owns them."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAt, UuidPk, one_of


class EvaluationRun(CreatedAt, Base):
    __tablename__ = "evaluation_runs"
    __table_args__ = (
        CheckConstraint(
            one_of("status", "queued", "running", "completed", "failed"), name="status"
        ),
        CheckConstraint(one_of("kind", "full", "safety"), name="kind"),
    )

    id: Mapped[UuidPk]
    # Empty when started from the command line.
    triggered_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    # "safety" runs test only the SQL validator, so they need no AI provider.
    kind: Mapped[str] = mapped_column(String(16), server_default="full")
    status: Mapped[str] = mapped_column(String(16), server_default="queued")
    total_cases: Mapped[int] = mapped_column(server_default="0")
    finished_cases: Mapped[int] = mapped_column(server_default="0")
    error_message: Mapped[str | None] = mapped_column(Text)
    llm_provider: Mapped[str] = mapped_column(String(32))
    llm_model: Mapped[str] = mapped_column(String(120))
    # Two runs can be compared only when these three match.
    benchmark_version: Mapped[str] = mapped_column(String(32))
    dataset_fingerprint: Mapped[str] = mapped_column(String(64))
    prompt_version: Mapped[str] = mapped_column(String(32))
    summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    completed_at: Mapped[datetime | None]


class EvaluationResult(CreatedAt, Base):
    """One benchmark question. NULL means "not measured", which is not the same as zero."""

    __tablename__ = "evaluation_results"
    __table_args__ = (
        UniqueConstraint("run_id", "case_id"),
        CheckConstraint(
            one_of("outcome", "answered", "clarification", "rejected", "refused", "error"),
            name="outcome",
        ),
    )

    id: Mapped[UuidPk]
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"))
    case_id: Mapped[str] = mapped_column(String(64))
    category: Mapped[str] = mapped_column(String(32))
    question: Mapped[str] = mapped_column(Text, server_default="")
    expected: Mapped[str] = mapped_column(String(16), server_default="answer")
    outcome: Mapped[str] = mapped_column(String(16))
    generated_sql: Mapped[str | None] = mapped_column(Text)
    behavior_correct: Mapped[bool | None]
    executed: Mapped[bool | None]
    result_correct: Mapped[bool | None]
    exact_match: Mapped[bool | None]
    hallucinated_schema: Mapped[bool | None]
    latency_ms: Mapped[int | None]
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    estimated_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    error_code: Mapped[str | None] = mapped_column(String(64))
