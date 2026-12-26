"""Workspaces the signed-in user belongs to."""

import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.dependencies import (
    Access,
    CurrentUser,
    SessionDep,
    SessionsDep,
    SettingsDep,
    find_access,
)
from app.api.schemas import Name, Page, Paging
from app.core.rate_limit import Limit, hit
from app.models import Workspace, WorkspaceMembership
from app.workspaces.service import create_workspace

router = APIRouter(prefix="/workspaces", tags=["workspaces"])

_CREATE = Limit("workspace-create", 20, timedelta(hours=1))


class WorkspaceCreate(BaseModel):
    name: Name


class WorkspaceResponse(BaseModel):
    id: uuid.UUID
    name: str
    role: str
    created_at: datetime

    @classmethod
    def build(cls, workspace: Workspace, role: str) -> "WorkspaceResponse":
        return cls(id=workspace.id, name=workspace.name, role=role, created_at=workspace.created_at)


@router.get("")
async def list_workspaces(
    user: CurrentUser, session: SessionDep, paging: Paging
) -> Page[WorkspaceResponse]:
    mine = WorkspaceMembership.user_id == user.id
    total = await session.scalar(select(func.count()).select_from(WorkspaceMembership).where(mine))
    rows = await session.execute(
        select(Workspace, WorkspaceMembership.role)
        .join(WorkspaceMembership, WorkspaceMembership.workspace_id == Workspace.id)
        .where(mine)
        .order_by(Workspace.created_at, Workspace.id)
        .limit(paging.limit)
        .offset(paging.offset)
    )
    return Page(
        items=[WorkspaceResponse.build(workspace, role) for workspace, role in rows],
        total=total or 0,
        **paging.model_dump(),
    )


@router.post("", status_code=201)
async def add_workspace(
    body: WorkspaceCreate,
    user: CurrentUser,
    session: SessionDep,
    sessions: SessionsDep,
    settings: SettingsDep,
) -> WorkspaceResponse:
    await hit(sessions, _CREATE, str(user.id))
    workspace = await create_workspace(session, settings, user, body.name)
    await session.commit()
    return WorkspaceResponse.build(workspace, "owner")


@router.get("/{workspace_id}")
async def get_workspace(
    workspace_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> WorkspaceResponse:
    access: Access = await find_access(session, user, workspace_id)
    return WorkspaceResponse.build(access.workspace, access.role)
