"""Turn database values into JSON that a browser can show without changing them."""

import datetime as dt
import json
import math
from decimal import Decimal
from typing import Any

MAX_TEXT = 2_000
_SAFE_INTEGER = 2**53
_EXACT_DECIMAL = Decimal(10) ** 13

_NUMBERS = {"int2", "int4", "int8", "numeric", "float4", "float8"}
_KINDS = {"date": "date", "timestamp": "datetime", "timestamptz": "datetime", "bool": "boolean"}


def kind_of(type_name: str) -> str:
    return "number" if type_name in _NUMBERS else _KINDS.get(type_name, "text")


def _short(text: str) -> str:
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT] + "…"


def to_json(value: Any) -> Any:
    match value:
        case None | bool():
            return value
        case int():
            # Browsers round bigger integers, so those travel as text.
            return value if abs(value) <= _SAFE_INTEGER else str(value)
        case float():
            return value if math.isfinite(value) else str(value)
        case Decimal():
            if not value.is_finite():
                return str(value)
            if value == value.to_integral_value():
                return to_json(int(value))
            # A float keeps 15 digits. Only a huge amount with decimals needs more.
            return float(value) if abs(value) < _EXACT_DECIMAL else str(value)
        case dt.datetime():
            return value.isoformat(timespec="seconds")
        case dt.date() | dt.time():
            return value.isoformat()
        case bytes():
            return "(binary)"
        case list() | tuple() | dict():
            return _short(json.dumps(value, default=str, ensure_ascii=False))
        case _:
            return _short(str(value))
