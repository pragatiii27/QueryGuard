"""Application factory. Run with: uvicorn app.main:create_app --factory"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

import structlog
from fastapi import APIRouter, FastAPI
from starlette.middleware.cors import CORSMiddleware

from app import maintenance
from app.api.v1 import health, overview
from app.auth import routes as auth
from app.connections import routes as connections
from app.connections.crypto import CredentialVault
from app.core.config import Settings, get_settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.core.website import add_website
from app.db.session import create_databases
from app.evaluation import routes as evaluations
from app.evaluation.service import fail_unfinished_runs
from app.execution.pools import AnalyticsPools
from app.llm.base import LlmClient
from app.llm.providers import create_llm
from app.queries import routes as queries
from app.queries.runner import QueryRunner, fail_unfinished
from app.workspaces import routes as workspaces

log = structlog.get_logger("app")


def create_app(settings: Settings | None = None, llm: LlmClient | None = None) -> FastAPI:
    """`llm` replaces the configured provider. Only tests use it."""
    settings = settings or get_settings()
    production = settings.app_env == "production"
    configure_logging(settings.log_level, json_output=production)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        databases = create_databases(settings)
        pools = AnalyticsPools()
        provider = llm or create_llm(settings)
        runner = QueryRunner(databases.sessions, settings, app.state.vault, provider, pools)
        app.state.databases = databases
        app.state.runner = runner
        try:
            stopped = await fail_unfinished(databases.sessions)
            stopped += await fail_unfinished_runs(databases.sessions)
            log.info("started", interrupted_jobs=stopped, llm=provider.model if provider else None)
        except Exception as error:
            # Start anyway. The health check then shows what is wrong with the database.
            log.warning("startup_check_failed", error_type=type(error).__name__)
        cleaner = asyncio.create_task(maintenance.run_forever(databases.sessions))
        try:
            yield
        finally:
            cleaner.cancel()
            with suppress(asyncio.CancelledError):
                await cleaner
            await runner.tasks.close()
            await pools.close()
            if provider is not None:
                await provider.close()
            await databases.close()

    app = FastAPI(
        title="QueryGuard AI",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None if production else "/docs",
        redoc_url=None,
        openapi_url=None if production else "/openapi.json",
    )
    app.state.settings = settings
    # Built here, so a bad key stops startup and not the first save.
    app.state.vault = CredentialVault.from_settings(settings)
    register_error_handlers(app)

    # The last one added runs first, so CORS headers are also set on error responses.
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-Workspace-Id"],
        expose_headers=["X-Request-ID"],
    )

    api = APIRouter(prefix="/api/v1")
    for routes in (health, auth, workspaces, connections, queries, overview, evaluations):
        api.include_router(routes.router)
    api.include_router(queries.saved_router)
    app.include_router(api)
    if settings.web_dir:
        add_website(app, settings.web_dir)
    return app
