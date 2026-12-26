"""Structured logging: JSON in production, readable text locally."""

import logging
from collections.abc import MutableMapping
from typing import Any

import structlog

REDACTED = "[redacted]"
_SENSITIVE_PARTS = (
    "password",
    "secret",
    "credential",
    "token",
    "api_key",
    "apikey",
    "authorization",
    "cookie",
)


def _is_sensitive(key: str) -> bool:
    lowered = key.lower()
    # Token counts are useful numbers, not credentials.
    if lowered.endswith("_tokens"):
        return False
    return any(part in lowered for part in _SENSITIVE_PARTS)


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: REDACTED if _is_sensitive(str(k)) else _redact(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_redact(item) for item in value]
    return value


def redact_sensitive(
    _logger: Any, _method: str, event: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    """Safety net: hide values stored under secret-looking keys, at any depth.

    It cannot spot a secret inside free text, so callers still must not log one.
    """
    for key in list(event):
        event[key] = REDACTED if _is_sensitive(key) else _redact(event[key])
    return event


def configure_logging(level: str, json_output: bool) -> None:
    logging.basicConfig(level=level, format="%(message)s")
    # Our middleware writes one structured line per request instead.
    logging.getLogger("uvicorn.access").disabled = True

    processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        redact_sensitive,
    ]
    if json_output:
        processors += [
            structlog.processors.dict_tracebacks,
            structlog.processors.JSONRenderer(),
        ]
    else:
        processors.append(structlog.dev.ConsoleRenderer())

    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(level)),
        cache_logger_on_first_use=False,
    )
