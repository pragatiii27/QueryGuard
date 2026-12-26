"""Settings, read from environment variables or the repo-level .env file."""

import ssl
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy import URL

REPO_ROOT = Path(__file__).resolve().parents[3]
ENV_FILE = REPO_ROOT / ".env"

# Role names are fixed because migrations grant privileges to them by name.
OWNER_ROLE = "queryguard_owner"
APP_ROLE = "queryguard_app"
DEMO_OWNER_ROLE = "queryguard_demo_owner"
READONLY_ROLE = "queryguard_readonly"

Secret = Annotated[SecretStr, Field(min_length=32)]
Password = Annotated[SecretStr, Field(min_length=16)]


class Settings(BaseSettings):
    """What the running API needs. It holds no admin or owner password on purpose."""

    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore", env_ignore_empty=True)

    app_env: Literal["local", "test", "production"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]

    db_host: str = "127.0.0.1"
    db_port: int = Field(default=5433, ge=1, le=65535)
    app_db_name: str = "queryguard"
    demo_db_name: str = "queryguard_demo"
    # Turn on when the database is on another computer. The certificate is then checked.
    db_require_tls: bool = False

    app_db_password: Password
    readonly_db_password: Password

    jwt_secret: Secret
    credential_keys: Secret
    allow_private_db_hosts: bool = False

    llm_provider: Literal["anthropic", "gemini", "openai_compatible"] | None = None
    llm_model: str | None = None
    llm_api_key: SecretStr | None = None
    llm_base_url: str | None = None
    llm_timeout_seconds: int = Field(default=60, ge=5, le=900)
    llm_temperature: float | None = Field(default=None, ge=0, le=2)
    llm_reasoning_effort: str | None = None
    llm_input_price: float | None = Field(default=None, ge=0)
    llm_output_price: float | None = Field(default=None, ge=0)

    max_result_rows: int = Field(default=1_000, ge=1, le=10_000)
    query_timeout_seconds: int = Field(default=15, ge=1, le=120)
    max_plan_cost: float = Field(default=5_000_000, gt=0)
    result_retention_days: int = Field(default=7, ge=1, le=90)
    allow_ui_evaluations: bool = False
    # Folder of the built website. When set, the API serves it from the same address.
    web_dir: Path | None = None

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value

    @field_validator("cors_origins")
    @classmethod
    def _no_wildcard(cls, value: list[str]) -> list[str]:
        if "*" in value:
            raise ValueError("CORS_ORIGINS must list exact origins, not '*'")
        return value

    def url(self, role: str, password: SecretStr, database: str) -> URL:
        return URL.create(
            "postgresql+asyncpg",
            username=role,
            password=password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=database,
        )

    @property
    def db_tls(self) -> ssl.SSLContext | Literal["prefer"]:
        return ssl.create_default_context() if self.db_require_tls else "prefer"

    @property
    def app_db_url(self) -> URL:
        return self.url(APP_ROLE, self.app_db_password, self.app_db_name)

    @property
    def demo_readonly_url(self) -> URL:
        return self.url(READONLY_ROLE, self.readonly_db_password, self.demo_db_name)


class AdminSettings(Settings):
    """Extra secrets for setup tools and migrations. Never loaded by the API."""

    postgres_user: str = "postgres"
    # Where the admin logs in first. Hosted databases may use another name, such as neondb.
    postgres_db: str = "postgres"
    postgres_password: SecretStr
    owner_db_password: Password
    demo_owner_db_password: Password

    @property
    def owner_db_url(self) -> URL:
        return self.url(OWNER_ROLE, self.owner_db_password, self.app_db_name)


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def get_admin_settings() -> AdminSettings:
    return AdminSettings()
