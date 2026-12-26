from app.core.logging import REDACTED, redact_sensitive


def test_secrets_are_hidden_at_any_depth() -> None:
    event = {
        "event": "login",
        "password": "hunter2",
        "request": {"Authorization": "Bearer abc", "items": [{"api_key": "sk-1"}]},
    }
    result = redact_sensitive(None, "info", event)
    assert result["password"] == REDACTED
    assert result["request"]["Authorization"] == REDACTED
    assert result["request"]["items"][0]["api_key"] == REDACTED
    assert result["event"] == "login"


def test_token_counts_stay_visible() -> None:
    assert redact_sensitive(None, "info", {"input_tokens": 42})["input_tokens"] == 42
