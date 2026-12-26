"""The running API against real PostgreSQL."""

import asyncpg
import pytest
from sqlalchemy.exc import DBAPIError

from app.core.config import OWNER_ROLE, AdminSettings
from app.db.session import create_databases
from tests.conftest import Connect, running_client

pytestmark = pytest.mark.postgres


async def test_ready_when_everything_is_up(database: AdminSettings) -> None:
    async with running_client(database) as client:
        response = await client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "app_database": "ok",
        "migrations": "current",
        "demo_database": "ok",
    }


async def test_not_ready_when_the_database_is_down(database: AdminSettings) -> None:
    broken = database.model_copy(update={"db_port": 1})
    async with running_client(broken) as client:
        assert (await client.get("/api/v1/health/live")).status_code == 200
        response = await client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json()["app_database"] == "unavailable"
    assert database.db_host not in response.text


async def test_not_ready_when_migrations_are_behind(
    connect: Connect, database: AdminSettings
) -> None:
    owner: asyncpg.Connection = await connect(OWNER_ROLE, database.app_db_name)
    current = await owner.fetchval("SELECT version_num FROM alembic_version")
    await owner.execute("UPDATE alembic_version SET version_num = 'old'")
    try:
        async with running_client(database) as client:
            response = await client.get("/api/v1/health/ready")
    finally:
        await owner.execute("UPDATE alembic_version SET version_num = $1", current)
        await owner.close()
    assert response.status_code == 503
    assert response.json()["migrations"] == "outdated"


async def test_only_listed_origins_may_call_the_api(database: AdminSettings) -> None:
    async with running_client(database) as client:
        good = await client.get("/api/v1/health/live", headers={"Origin": "http://localhost:5173"})
        bad = await client.get("/api/v1/health/live", headers={"Origin": "http://evil.test"})
    assert good.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "access-control-allow-origin" not in bad.headers


async def test_api_analytics_engine_cannot_write(database: AdminSettings) -> None:
    databases = create_databases(database)
    try:
        async with databases.demo.connect() as conn:
            with pytest.raises(DBAPIError):
                await conn.exec_driver_sql("DELETE FROM shop.payments")
    finally:
        await databases.close()
