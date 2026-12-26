"""One small interface for every AI provider."""

from dataclasses import dataclass
from typing import Any, Literal, Protocol

MESSAGES = {
    "llm_not_configured": "No AI provider is set up yet. See Settings for the steps.",
    "llm_auth": "The AI provider refused the API key. Check LLM_API_KEY.",
    "llm_model_not_found": "The AI provider does not know this model. Check LLM_MODEL.",
    "llm_rate_limited": "The AI provider's limit is reached. Wait a while and try again.",
    "llm_timeout": "The AI provider took too long to answer.",
    "llm_unavailable": "The AI provider cannot be reached right now.",
    "llm_bad_request": "The AI provider did not accept the request. Check the LLM settings.",
    "llm_bad_reply": "The AI gave an answer we could not read. Please try again.",
    "llm_refused": "The AI declined to answer this question.",
}


class LlmError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(MESSAGES[code])
        self.code = code
        self.message = MESSAGES[code]


@dataclass(frozen=True)
class Message:
    role: Literal["user", "assistant"]
    text: str


@dataclass(frozen=True)
class LlmRequest:
    system: str
    messages: list[Message]
    schema_name: str
    # JSON Schema. Every object lists all its keys as required, which all providers accept.
    schema: dict[str, Any]
    max_tokens: int = 4_000


@dataclass(frozen=True)
class LlmReply:
    text: str
    # None when the provider does not report it.
    input_tokens: int | None
    output_tokens: int | None


class LlmClient(Protocol):
    provider: str
    model: str

    async def complete(self, request: LlmRequest) -> LlmReply: ...

    async def close(self) -> None: ...
