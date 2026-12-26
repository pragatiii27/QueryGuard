"""Turn a model's text into a checked object."""

import re
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from app.llm.base import LlmError

M = TypeVar("M", bound=BaseModel)


def parse_reply(text: str, model: type[M]) -> M:
    """Small local models sometimes wrap JSON in a code block, so that is accepted too."""
    fenced = re.fullmatch(r"\s*```(?:json)?\s*(.*?)\s*```\s*", text, re.DOTALL)
    try:
        return model.model_validate_json(fenced.group(1) if fenced else text)
    except ValidationError:
        raise LlmError("llm_bad_reply") from None


def closed_object(**properties: dict[str, Any]) -> dict[str, Any]:
    """A JSON Schema object where every key is required and no other key is allowed."""
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }
