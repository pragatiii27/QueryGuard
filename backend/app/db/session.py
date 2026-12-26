"""Database engines. The app database and analytics database never share one."""

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings


@dataclass(frozen=True)
class Databases:
    app: AsyncEngine
    demo: AsyncEngine
    sessions: async_sessionmaker[AsyncSession]

    async def close(self) -> None:
        await self.app.dispose()
        await self.demo.dispose()


def create_databases(settings: Settings) -> Databases:
    app_engine = create_async_engine(
        settings.app_db_url,
        pool_size=10,
        max_overflow=10,
        pool_timeout=5,
        pool_pre_ping=True,
        connect_args={"ssl": settings.db_tls, "timeout": 5, "command_timeout": 15},
    )
    demo_engine = create_async_engine(
        settings.demo_readonly_url,
        pool_size=2,
        max_overflow=3,
        pool_timeout=5,
        pool_pre_ping=True,
        connect_args={"ssl": settings.db_tls, "timeout": 5, "command_timeout": 20},
    )
    return Databases(
        app=app_engine,
        demo=demo_engine,
        sessions=async_sessionmaker(app_engine, expire_on_commit=False),
    )
