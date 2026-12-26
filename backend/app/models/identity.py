"""Users, login sessions, workspaces and memberships."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAt, Timestamps, UuidPk, one_of


class User(Timestamps, Base):
    __tablename__ = "users"

    id: Mapped[UuidPk]
    email: Mapped[str] = mapped_column(String(320))
    display_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(server_default=text("true"))


# Asha@x.com and asha@x.com are the same account.
Index("uq_users_email_lower", func.lower(User.email), unique=True)


class RefreshToken(CreatedAt, Base):
    """One row per issued refresh token. Only a hash is stored.

    Tokens rotate on every use. All tokens from one login share a `family_id`, so if an
    already used token shows up again (a sign of theft) the whole family is revoked.
    """

    __tablename__ = "refresh_tokens"

    id: Mapped[UuidPk]
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    family_id: Mapped[uuid.UUID] = mapped_column(index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]


class Workspace(Timestamps, Base):
    __tablename__ = "workspaces"

    id: Mapped[UuidPk]
    name: Mapped[str] = mapped_column(String(120))


class WorkspaceMembership(CreatedAt, Base):
    __tablename__ = "workspace_memberships"
    __table_args__ = (CheckConstraint(one_of("role", "owner", "admin", "member"), name="role"),)

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[str] = mapped_column(String(16))
