import pytest
from pydantic import ValidationError

from app.core.config import AdminSettings, Settings
from app.devtools.init_env import complete

GOOD = {
    "app_db_password": "a" * 24,
    "readonly_db_password": "b" * 24,
    "jwt_secret": "c" * 40,
    "credential_keys": "d" * 44,
}


def make(**changes: object) -> Settings:
    return Settings(_env_file=None, **{**GOOD, **changes})


def test_missing_or_short_passwords_stop_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APP_DB_PASSWORD", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{k: v for k, v in GOOD.items() if k != "app_db_password"})
    with pytest.raises(ValidationError):
        make(app_db_password="short")


def test_cors_accepts_a_list_but_not_a_wildcard() -> None:
    settings = make(cors_origins="http://a.test, http://b.test")
    assert settings.cors_origins == ["http://a.test", "http://b.test"]
    with pytest.raises(ValidationError):
        make(cors_origins="*")


def test_passwords_do_not_show_up_when_settings_are_printed() -> None:
    settings = make()
    for text in (repr(settings), str(settings.app_db_url), repr(settings.demo_readonly_url)):
        assert "a" * 24 not in text
        assert "b" * 24 not in text
        assert "c" * 40 not in text


def test_api_settings_do_not_know_the_admin_passwords() -> None:
    admin_only = set(AdminSettings.model_fields) - set(Settings.model_fields)
    assert {"postgres_password", "owner_db_password", "demo_owner_db_password"} <= admin_only


TEMPLATE = "# help\nAPP_ENV=local\nAPP_DB_PASSWORD=\nOWNER_DB_PASSWORD=\nJWT_SECRET=\n"


def values(text: str) -> dict[str, str]:
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line)


def test_init_env_gives_every_role_its_own_password() -> None:
    result = values(complete(TEMPLATE, "")[0])
    assert result["APP_ENV"] == "local"
    assert len(result["APP_DB_PASSWORD"]) >= 32
    assert result["APP_DB_PASSWORD"] != result["OWNER_DB_PASSWORD"]


def test_init_env_adds_new_settings_and_keeps_old_ones() -> None:
    existing = "APP_ENV=test\nAPP_DB_PASSWORD=keep=me\nMINE=1\nJWT_SECRET=\n"
    text, added = complete(TEMPLATE, existing)
    assert added == ["OWNER_DB_PASSWORD", "JWT_SECRET"]
    result = values(text)
    assert result["APP_DB_PASSWORD"] == "keep=me"
    assert (result["APP_ENV"], result["MINE"]) == ("test", "1")
    assert text.count("JWT_SECRET=") == 1
    assert complete(TEMPLATE, text) == (text, [])


def test_init_env_adds_optional_settings_empty() -> None:
    text, added = complete("LLM_MODEL=\n", "A=1\n")
    assert (text, added) == ("A=1\nLLM_MODEL=\n", ["LLM_MODEL"])
    assert complete("LLM_MODEL=\n", text) == (text, [])
