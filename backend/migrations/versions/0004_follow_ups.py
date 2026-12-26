"""follow-up questions

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _origins(values: str) -> None:
    op.execute("ALTER TABLE queries DROP CONSTRAINT ck_queries_origin")
    op.execute(f"ALTER TABLE queries ADD CONSTRAINT ck_queries_origin CHECK (origin IN ({values}))")


def upgrade() -> None:
    _origins("'ask', 'reply', 'follow_up', 'rerun', 'saved'")


def downgrade() -> None:
    op.execute("UPDATE queries SET origin = 'ask' WHERE origin = 'follow_up'")
    _origins("'ask', 'reply', 'rerun', 'saved'")
