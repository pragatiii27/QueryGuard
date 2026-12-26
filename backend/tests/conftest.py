"""Shared fixtures.

Tests marked `postgres` use a real server with throwaway databases. If the server is down
they fail instead of skipping, because a silent skip would look like a pass.
"""

import os

# Set before the app reads its settings, so tests can never touch development data.
os.environ["APP_ENV"] = "test"
os.environ["APP_DB_NAME"] = "queryguard_test"
os.environ["DEMO_DB_NAME"] = "queryguard_demo_test"
# Tests never call a real AI provider, even when one is set up on this computer.
os.environ["LLM_PROVIDER"] = ""
os.environ["LLM_MODEL"] = ""
os.environ["LLM_API_KEY"] = ""
os.environ["LLM_BASE_URL"] = ""
os.environ["ALLOW_UI_EVALUATIONS"] = "true"

import asyncio
import random
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

import asyncpg
import pytest
from httpx import ASGITransport, AsyncClient, Response
from pydantic import SecretStr

from app.core.config import (
    APP_ROLE,
    OWNER_ROLE,
    READONLY_ROLE,
    AdminSettings,
    get_admin_settings,
)
from app.devtools.provision import connect_admin
from app.devtools.setup import run_setup
from app.llm.base import LlmClient
from app.main import create_app


async def _drop_test_databases(settings: AdminSettings) -> None:
    conn = await connect_admin(settings)
    try:
        for name in (settings.app_db_name, settings.demo_db_name):
            assert name.endswith("_test"), "refusing to drop a non-test database"
            await conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    finally:
        await conn.close()


@pytest.fixture(scope="session")
def database() -> AdminSettings:
    """Fresh test databases, built by the same setup code developers run."""
    settings = get_admin_settings()
    asyncio.run(_drop_test_databases(settings))
    run_setup(settings)
    return settings


Connect = Callable[[str, str], Awaitable[asyncpg.Connection]]


@pytest.fixture
def connect(database: AdminSettings) -> Connect:
    passwords: dict[str, SecretStr] = {
        OWNER_ROLE: database.owner_db_password,
        APP_ROLE: database.app_db_password,
        READONLY_ROLE: database.readonly_db_password,
    }

    async def _connect(role: str, name: str) -> asyncpg.Connection:
        return await asyncpg.connect(
            host=database.db_host,
            port=database.db_port,
            user=role,
            password=passwords[role].get_secret_value(),
            database=name,
        )

    return _connect


@pytest.fixture
async def app_conn(connect: Connect, database: AdminSettings) -> AsyncIterator[asyncpg.Connection]:
    """App database as the API's own role. Everything is rolled back afterwards."""
    conn = await connect(APP_ROLE, database.app_db_name)
    transaction = conn.transaction()
    await transaction.start()
    yield conn
    await transaction.rollback()
    await conn.close()


@pytest.fixture
async def readonly(connect: Connect, database: AdminSettings) -> AsyncIterator[asyncpg.Connection]:
    """Demo database as the read-only analytics role."""
    conn = await connect(READONLY_ROLE, database.demo_db_name)
    yield conn
    await conn.close()


@asynccontextmanager
async def running_client(
    settings: AdminSettings, llm: LlmClient | None = None
) -> AsyncIterator[AsyncClient]:
    app = create_app(settings, llm)
    # A new address each time, so tests do not use up each other's rate limits.
    address = f"198.18.{random.randrange(256)}.{random.randrange(256)}"
    transport = ASGITransport(app=app, raise_app_exceptions=False, client=(address, 50000))
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=transport, base_url="http://test") as client,
    ):
        yield client


@pytest.fixture
async def client(database: AdminSettings) -> AsyncIterator[AsyncClient]:
    async with running_client(database) as running:
        yield running


PASSWORD = "correct horse battery"


@dataclass
class Person:
    """A signed-in user with a workspace."""

    client: AsyncClient
    email: str
    token: str
    workspace: str = ""
    refresh_token: str = field(default="", repr=False)

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}", "X-Workspace-Id": self.workspace}

    async def call(self, method: str, path: str, **kwargs: Any) -> Response:
        return await self.client.request(method, f"/api/v1{path}", headers=self.headers, **kwargs)


async def sign_up(client: AsyncClient) -> Person:
    email = f"{uuid.uuid4().hex}@example.com"
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": PASSWORD, "display_name": "Asha"},
    )
    assert response.status_code == 201, response.text
    person = Person(client, email, response.json()["access_token"])
    person.refresh_token = response.cookies["qg_refresh"]
    # Each test sends the cookie itself, so two people never mix.
    client.cookies.clear()
    person.workspace = (await person.call("GET", "/workspaces")).json()["items"][0]["id"]
    return person


@pytest.fixture
async def asha(client: AsyncClient) -> Person:
    return await sign_up(client)


@pytest.fixture
async def ben(client: AsyncClient) -> Person:
    return await sign_up(client)
