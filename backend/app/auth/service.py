"""Accounts and login sessions."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app import audit
from app.auth.passwords import hash_password, verify_password
from app.auth.tokens import hash_refresh_token, new_refresh_token
from app.core.config import Settings
from app.core.errors import AppError
from app.models import RefreshToken, User
from app.workspaces.service import create_workspace

SESSION_LIFETIME = timedelta(days=14)
# Two browser tabs can refresh at the same moment. That is not theft.
REUSE_GRACE = timedelta(seconds=10)


async def register(
    session: AsyncSession,
    settings: Settings,
    *,
    email: str,
    password: str,
    display_name: str,
    ip: str,
) -> tuple[User, str]:
    """Create the user, a first workspace and a login session, all or nothing."""
    user = User(email=email, display_name=display_name, password_hash=await hash_password(password))
    session.add(user)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise AppError("email_taken", "An account with this email already exists.", 409) from None
    await create_workspace(session, settings, user, "My workspace")
    refresh_token = _start_session(session, user.id)
    audit.record(session, "auth.register", user_id=user.id, ip=ip)
    await session.commit()
    return user, refresh_token


async def login(session: AsyncSession, *, email: str, password: str, ip: str) -> tuple[User, str]:
    user = await session.scalar(select(User).where(func.lower(User.email) == email.lower()))
    # Checking a password is slow on purpose, so do not hold a connection meanwhile.
    await session.commit()
    password_ok = await verify_password(user.password_hash if user else None, password)
    if user is None or not password_ok or not user.is_active:
        audit.record(session, "auth.login", "failure", user_id=user.id if user else None, ip=ip)
        await session.commit()
        # One message for every cause, so it does not reveal which emails exist.
        raise AppError("login_failed", "The email or password is wrong.", 401)
    refresh_token = _start_session(session, user.id)
    audit.record(session, "auth.login", user_id=user.id, ip=ip)
    await session.commit()
    return user, refresh_token


def _start_session(session: AsyncSession, user_id: uuid.UUID) -> str:
    return _issue(session, user_id, uuid.uuid4(), datetime.now(UTC) + SESSION_LIFETIME)


def _issue(
    session: AsyncSession, user_id: uuid.UUID, family_id: uuid.UUID, expires_at: datetime
) -> str:
    token = new_refresh_token()
    session.add(
        RefreshToken(
            user_id=user_id,
            family_id=family_id,
            token_hash=hash_refresh_token(token),
            expires_at=expires_at,
        )
    )
    return token


async def refresh(session: AsyncSession, token: str, ip: str) -> tuple[User, str]:
    """Swap a refresh token for a new one. Each token works once."""
    now = datetime.now(UTC)
    # The lock makes two requests with the same token take turns.
    row = await session.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == hash_refresh_token(token))
        .with_for_update()
    )
    if row is None or row.revoked_at is not None or row.expires_at <= now:
        raise _session_ended()

    if row.used_at is not None and now - row.used_at > REUSE_GRACE:
        # Someone kept a copy. We cannot tell who is the thief, so everyone signs in again.
        await _revoke(session, RefreshToken.family_id == row.family_id)
        audit.record(session, "auth.token_reuse", "failure", user_id=row.user_id, ip=ip)
        await session.commit()
        raise _session_ended()

    user = await session.get(User, row.user_id)
    if user is None or not user.is_active:
        raise _session_ended()
    row.used_at = row.used_at or now
    # The end date is copied, so refreshing cannot keep a session alive forever.
    new_token = _issue(session, user.id, row.family_id, row.expires_at)
    await session.commit()
    return user, new_token


async def logout(session: AsyncSession, token: str) -> None:
    row = await session.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(token))
    )
    if row is None:
        return
    await _revoke(session, RefreshToken.family_id == row.family_id)
    audit.record(session, "auth.logout", user_id=row.user_id)
    await session.commit()


async def change_password(
    session: AsyncSession, user: User, *, current: str, new: str, ip: str
) -> str:
    """Set a new password, end every other session, and return a new one for this browser."""
    if not await verify_password(user.password_hash, current):
        audit.record(session, "auth.password_change", "failure", user_id=user.id, ip=ip)
        await session.commit()
        raise AppError("wrong_password", "Your current password is wrong.", 400)
    user.password_hash = await hash_password(new)
    await _revoke(session, RefreshToken.user_id == user.id)
    refresh_token = _start_session(session, user.id)
    audit.record(session, "auth.password_change", user_id=user.id, ip=ip)
    await session.commit()
    return refresh_token


async def _revoke(session: AsyncSession, condition: object) -> None:
    await session.execute(
        update(RefreshToken)
        .where(condition, RefreshToken.revoked_at.is_(None))  # type: ignore[arg-type]
        .values(revoked_at=func.now())
    )


def _session_ended() -> AppError:
    return AppError("session_ended", "Your session has ended. Please sign in again.", 401)
