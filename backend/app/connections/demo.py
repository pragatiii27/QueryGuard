"""The built-in demo shop, offered to every workspace."""

from datetime import date

from app.connections.hosts import Target
from app.connections.probe import Login
from app.core.config import READONLY_ROLE, Settings
from app.models import DatabaseConnection

DEMO_NAME = "Demo shop"
DEMO_SCHEMA = "shop"
REFERENCE_DATE = date(2026, 12, 31)  # "today" as far as the demo data is concerned


def demo_connection(settings: Settings) -> DatabaseConnection:
    """A new row. Its password is not stored, because it always comes from settings."""
    return DatabaseConnection(
        name=DEMO_NAME,
        is_demo=True,
        host=settings.db_host,
        port=settings.db_port,
        database_name=settings.demo_db_name,
        username=READONLY_ROLE,
        allowed_schemas=[DEMO_SCHEMA],
        excluded_tables=[],
        reference_date=REFERENCE_DATE,
        # Made-up data, so sending rows to an LLM provider harms no one.
        share_results_with_llm=True,
    )


def demo_login(settings: Settings) -> Login:
    """Read from settings each time, so nothing stored in a row can redirect it."""
    tls = settings.db_tls
    return Login(
        target=Target(settings.db_host, settings.db_host, is_public=False),
        port=settings.db_port,
        database=settings.demo_db_name,
        username=READONLY_ROLE,
        password=settings.readonly_db_password,
        tls=None if isinstance(tls, str) else tls,
    )
