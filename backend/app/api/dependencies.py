"""Things most endpoints need: settings, a session, the user and the workspace."""

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.tokens import read_access_token
from app.core.config import Settings
from app.core.errors import AppError
from app.db.session import Databases
from app.models import User, Workspace, WorkspaceMembership


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_sessions(request: Request) -> async_sessionmaker[AsyncSession]:
    databases: Databases = request.app.state.databases
    return databases.sessions


SettingsDep = Annotated[Settings, Depends(get_settings)]
SessionsDep = Annotated[async_sessionmaker[AsyncSession], Depends(get_sessions)]


async def get_session(sessions: SessionsDep) -> AsyncIterator[AsyncSession]:
    """Nothing is saved unless the endpoint commits."""
    async with sessions() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]
_bearer = HTTPBearer(auto_error=False, description="Access token from login")


def client_ip(request: Request) -> str:
    """The direct peer. Behind a proxy, run uvicorn with --proxy-headers."""
    return request.client.host if request.client else "unknown"


ClientIp = Annotated[str, Depends(client_ip)]


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    session: SessionDep,
    settings: SettingsDep,
) -> User:
    user_id = read_access_token(credentials.credentials, settings) if credentials else None
    # Loaded every time, so a disabled account stops working at once.
    user = await session.get(User, user_id) if user_id else None
    # Hand the connection back. The rate limiter needs one of its own, and requests that hold
    # one while they wait for a second would block each other under load.
    await session.commit()
    if user is None or not user.is_active:
        raise AppError(
            "not_authenticated", "Please sign in.", 401, headers={"WWW-Authenticate": "Bearer"}
        )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


@dataclass(frozen=True)
class Access:
    """Proof that `user` belongs to `workspace`. Every scoped query filters on it."""

    user: User
    workspace: Workspace
    role: str

    @property
    def can_manage(self) -> bool:
        return self.role in ("owner", "admin")


async def find_access(session: AsyncSession, user: User, workspace_id: uuid.UUID) -> Access:
    row = (
        await session.execute(
            select(Workspace, WorkspaceMembership.role)
            .join(WorkspaceMembership, WorkspaceMembership.workspace_id == Workspace.id)
            .where(Workspace.id == workspace_id, WorkspaceMembership.user_id == user.id)
        )
    ).one_or_none()
    if row is None:
        # The same answer for "not yours" and "does not exist", so IDs cannot be probed.
        raise AppError("workspace_not_found", "Workspace not found.", 404)
    return Access(user=user, workspace=row[0], role=row[1])


async def get_access(
    session: SessionDep, user: CurrentUser, x_workspace_id: Annotated[uuid.UUID, Header()]
) -> Access:
    access = await find_access(session, user, x_workspace_id)
    await session.commit()  # for the same reason as above
    return access


AccessDep = Annotated[Access, Depends(get_access)]


async def get_manager_access(access: AccessDep) -> Access:
    if not access.can_manage:
        raise AppError("forbidden", "Only workspace owners and admins can do this.", 403)
    return access


ManagerAccess = Annotated[Access, Depends(get_manager_access)]
