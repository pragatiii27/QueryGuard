"""Database connections of one workspace. Passwords go in and never come out."""

import re
import uuid
from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import AfterValidator, BaseModel, Field, SecretStr

from app.api.dependencies import AccessDep, ManagerAccess, SessionDep, SessionsDep, SettingsDep
from app.api.schemas import Name, Page, Paging
from app.connections import service
from app.connections.crypto import CredentialVault
from app.connections.errors import WARNINGS, ConnectionProblem
from app.core.rate_limit import Limit, hit
from app.models import DatabaseConnection, SchemaSnapshot
from app.schema.document import SchemaDocument, Table

router = APIRouter(prefix="/connections", tags=["connections"])

# Also slows down anyone who uses us to try passwords on other people's servers.
_OUTGOING = Limit("connection-test", 20, timedelta(minutes=10))


def _host(value: str) -> str:
    value = value.strip()
    if not re.fullmatch(r"[A-Za-z0-9._:-]{1,253}", value):
        raise ValueError("Enter only a host name or IP address")
    return value


def _printable(value: str) -> str:
    if not value.isprintable():
        raise ValueError("Contains characters that are not allowed")
    return value


def _no_zero_byte(value: SecretStr) -> SecretStr:
    if "\0" in value.get_secret_value():
        raise ValueError("Contains characters that are not allowed")
    return value


Identifier = Annotated[str, Field(min_length=1, max_length=63), AfterValidator(_printable)]


class ConnectionCreate(BaseModel):
    name: Name
    host: Annotated[str, AfterValidator(_host)]
    port: Annotated[int, Field(ge=1, le=65535)] = 5432
    database_name: Identifier
    username: Identifier
    password: Annotated[
        SecretStr, Field(min_length=1, max_length=1000), AfterValidator(_no_zero_byte)
    ]


class Notice(BaseModel):
    code: str
    message: str


class ConnectionResponse(BaseModel):
    """There is no password field here, not even a hidden one."""

    id: uuid.UUID
    name: str
    is_demo: bool
    database_type: Literal["postgresql"] = "postgresql"
    host: str
    port: int
    database_name: str
    username: str
    status: str
    last_checked_at: datetime | None
    warnings: list[Notice]
    share_results_with_llm: bool
    created_at: datetime

    @classmethod
    def build(cls, row: DatabaseConnection) -> "ConnectionResponse":
        return cls(
            id=row.id,
            name=row.name,
            is_demo=row.is_demo,
            host=row.host,
            port=row.port,
            database_name=row.database_name,
            username=row.username,
            status=row.status,
            last_checked_at=row.last_checked_at,
            warnings=[Notice(code=c, message=WARNINGS[c]) for c in row.privilege_warnings],
            share_results_with_llm=row.share_results_with_llm,
            created_at=row.created_at,
        )


class ConnectionUpdate(BaseModel):
    share_results_with_llm: bool | None = None
    excluded_tables: Annotated[list[str], Field(max_length=2_000)] | None = None


class TableResponse(Table):
    is_included: bool


class SchemaResponse(BaseModel):
    refreshed_at: datetime
    tables: list[TableResponse]

    @classmethod
    def build(cls, row: DatabaseConnection, snapshot: SchemaSnapshot) -> "SchemaResponse":
        document = SchemaDocument.model_validate(snapshot.document)
        hidden = set(row.excluded_tables)
        return cls(
            refreshed_at=snapshot.created_at,
            tables=[
                TableResponse(**table.model_dump(), is_included=table.full_name not in hidden)
                for table in document.tables
            ],
        )


class TestResponse(BaseModel):
    connection: ConnectionResponse
    problem: Notice | None

    @classmethod
    def build(cls, row: DatabaseConnection, problem: ConnectionProblem | None) -> "TestResponse":
        notice = Notice(code=problem.code, message=problem.message) if problem else None
        return cls(connection=ConnectionResponse.build(row), problem=notice)


def get_vault(request: Request) -> CredentialVault:
    vault: CredentialVault = request.app.state.vault
    return vault


VaultDep = Annotated[CredentialVault, Depends(get_vault)]


@router.get("")
async def list_connections(
    access: AccessDep, session: SessionDep, paging: Paging
) -> Page[ConnectionResponse]:
    rows, total = await service.list_connections(session, access, paging.limit, paging.offset)
    return Page(
        items=[ConnectionResponse.build(row) for row in rows], total=total, **paging.model_dump()
    )


@router.post("", status_code=201)
async def add_connection(
    body: ConnectionCreate,
    access: ManagerAccess,
    session: SessionDep,
    sessions: SessionsDep,
    settings: SettingsDep,
    vault: VaultDep,
) -> ConnectionResponse:
    """Test the connection and save it if it works."""
    await hit(sessions, _OUTGOING, str(access.user.id))
    row = await service.add_connection(session, access, settings, vault, **dict(body))
    return ConnectionResponse.build(row)


@router.post("/demo", status_code=201)
async def add_demo(
    access: ManagerAccess, session: SessionDep, settings: SettingsDep
) -> ConnectionResponse:
    """Bring the demo database back after deleting it."""
    return ConnectionResponse.build(await service.add_demo(session, access, settings))


@router.get("/{connection_id}")
async def get_connection(
    connection_id: uuid.UUID, access: AccessDep, session: SessionDep
) -> ConnectionResponse:
    return ConnectionResponse.build(await service.get_connection(session, access, connection_id))


@router.post("/{connection_id}/test")
async def test_connection(
    connection_id: uuid.UUID,
    access: AccessDep,
    session: SessionDep,
    sessions: SessionsDep,
    settings: SettingsDep,
    vault: VaultDep,
) -> TestResponse:
    await hit(sessions, _OUTGOING, str(access.user.id))
    row, problem = await service.test_connection(session, access, settings, vault, connection_id)
    return TestResponse.build(row, problem)


@router.patch("/{connection_id}")
async def update_connection(
    connection_id: uuid.UUID, body: ConnectionUpdate, access: ManagerAccess, session: SessionDep
) -> ConnectionResponse:
    """Choose which tables may be used, and whether the AI may see result rows."""
    row = await service.update_connection(session, access, connection_id, **dict(body))
    return ConnectionResponse.build(row)


@router.get("/{connection_id}/schema")
async def get_schema(
    connection_id: uuid.UUID, access: AccessDep, session: SessionDep
) -> SchemaResponse:
    return SchemaResponse.build(*await service.get_schema(session, access, connection_id))


@router.post("/{connection_id}/refresh-schema")
async def refresh_schema(
    connection_id: uuid.UUID,
    access: AccessDep,
    session: SessionDep,
    sessions: SessionsDep,
    settings: SettingsDep,
    vault: VaultDep,
) -> SchemaResponse:
    await hit(sessions, _OUTGOING, str(access.user.id))
    return SchemaResponse.build(
        *await service.refresh_schema(session, access, settings, vault, connection_id)
    )


@router.delete("/{connection_id}", status_code=204)
async def delete_connection(
    connection_id: uuid.UUID, access: ManagerAccess, session: SessionDep
) -> None:
    await service.delete_connection(session, access, connection_id)
