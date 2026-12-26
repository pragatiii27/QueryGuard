"""A stand-in for the AI provider. It is a fake: tests that use it say nothing about how good
a real model is. The benchmark measures that."""

import json
from collections.abc import Callable
from typing import Any

from app.llm.base import LlmError, LlmReply, LlmRequest


def sql_reply(sql: str, **changes: Any) -> dict[str, Any]:
    return {
        "status": "sql",
        "sql": sql,
        "explanation": "Counts orders.",
        "assumptions": [],
        "message": "",
        **changes,
    }


def message_reply(status: str, message: str) -> dict[str, Any]:
    return {"status": status, "sql": "", "explanation": "", "assumptions": [], "message": message}


Scripted = dict[str, Any] | str | LlmError | Callable[[LlmRequest], dict[str, Any]]


class FakeLlm:
    provider = "fake"
    model = "fake-1"

    def __init__(self, *replies: Scripted) -> None:
        self.replies = list(replies)
        self.requests: list[LlmRequest] = []

    async def complete(self, request: LlmRequest) -> LlmReply:
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, LlmError):
            raise reply
        if callable(reply):
            reply = reply(request)
        text = reply if isinstance(reply, str) else json.dumps(reply)
        return LlmReply(text, 100, 20)

    async def close(self) -> None:
        return None
