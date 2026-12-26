"""questions and evaluation

Revision ID: 0003
Revises: 0002
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD_STATUSES = (
    "'queued', 'generating', 'validating', 'executing', 'explaining', 'succeeded', "
    "'needs_clarification', 'rejected', 'failed'"
)


def _query_status(values: str) -> None:
    op.execute("ALTER TABLE queries DROP CONSTRAINT ck_queries_status")
    op.execute(f"ALTER TABLE queries ADD CONSTRAINT ck_queries_status CHECK (status IN ({values}))")


def upgrade() -> None:
    op.add_column(
        "database_connections",
        sa.Column("excluded_tables", JSONB, server_default=sa.text("'[]'"), nullable=False),
    )

    _query_status(_OLD_STATUSES + ", 'cannot_answer'")
    op.add_column(
        "queries", sa.Column("origin", sa.String(16), server_default="ask", nullable=False)
    )
    op.create_check_constraint(
        op.f("ck_queries_origin"), "queries", "origin IN ('ask', 'reply', 'rerun', 'saved')"
    )
    op.add_column("queries", sa.Column("reply", sa.Text(), nullable=True))
    op.add_column("queries", sa.Column("chart", JSONB, nullable=True))

    op.add_column(
        "evaluation_runs", sa.Column("kind", sa.String(16), server_default="full", nullable=False)
    )
    op.create_check_constraint(
        op.f("ck_evaluation_runs_kind"), "evaluation_runs", "kind IN ('full', 'safety')"
    )
    for name in ("total_cases", "finished_cases"):
        op.add_column(
            "evaluation_runs", sa.Column(name, sa.Integer(), server_default="0", nullable=False)
        )
    op.add_column("evaluation_runs", sa.Column("error_message", sa.Text(), nullable=True))
    op.add_column(
        "evaluation_results", sa.Column("question", sa.Text(), server_default="", nullable=False)
    )
    op.add_column(
        "evaluation_results",
        sa.Column("expected", sa.String(16), server_default="answer", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("evaluation_results", "expected")
    op.drop_column("evaluation_results", "question")
    op.drop_column("evaluation_runs", "error_message")
    op.drop_column("evaluation_runs", "finished_cases")
    op.drop_column("evaluation_runs", "total_cases")
    op.drop_column("evaluation_runs", "kind")
    op.drop_column("queries", "chart")
    op.drop_column("queries", "reply")
    op.drop_column("queries", "origin")
    op.execute("UPDATE queries SET status = 'failed' WHERE status = 'cannot_answer'")
    _query_status(_OLD_STATUSES)
    op.drop_column("database_connections", "excluded_tables")
