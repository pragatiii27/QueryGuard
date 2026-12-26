"""Adapters for Claude, Gemini, and anything that speaks the OpenAI chat format."""

import asyncio
from abc import ABC, abstractmethod
from typing import Any

import httpx
import structlog

from app.core.config import Settings
from app.llm.base import LlmClient, LlmError, LlmReply, LlmRequest

log = structlog.get_logger("llm")

MAX_RETRIES = 2
MAX_WAIT_SECONDS = 10.0
_RETRY_STATUS = {429, 500, 502, 503, 504, 529}


class HttpLlmClient(ABC):
    """Sends the request, retries short outages, and maps failures to our own errors."""

    provider: str

    def __init__(
        self,
        *,
        model: str,
        api_key: str | None,
        base_url: str,
        timeout_seconds: float,
        transport: httpx.AsyncBaseTransport | None = None,
        first_wait_seconds: float = 1.0,
    ) -> None:
        self.model = model
        self._first_wait = first_wait_seconds
        self._timeout = timeout_seconds
        self._http = httpx.AsyncClient(
            base_url=base_url.rstrip("/") + "/",
            headers=self._headers(api_key),
            timeout=httpx.Timeout(timeout_seconds, connect=10),
            transport=transport,
        )

    @abstractmethod
    def _headers(self, api_key: str | None) -> dict[str, str]: ...

    @abstractmethod
    def _request(self, request: LlmRequest) -> tuple[str, dict[str, Any]]:
        """Return the path and the JSON body."""

    @abstractmethod
    def _reply(self, data: dict[str, Any]) -> LlmReply:
        """Read the answer. KeyError, IndexError and TypeError mean a bad reply."""

    async def close(self) -> None:
        await self._http.aclose()

    async def complete(self, request: LlmRequest) -> LlmReply:
        try:
            # One limit for all attempts together, so retries cannot add up.
            async with asyncio.timeout(self._timeout):
                return self._read(await self._send(request))
        except TimeoutError:
            raise LlmError("llm_timeout") from None

    async def _send(self, request: LlmRequest) -> httpx.Response:
        path, body = self._request(request)
        wait = self._first_wait
        for attempt in range(MAX_RETRIES + 1):
            is_last = attempt == MAX_RETRIES
            try:
                response = await self._http.post(path, json=body)
            except httpx.TimeoutException:
                raise LlmError("llm_timeout") from None
            except httpx.HTTPError as error:
                log.warning("llm_unreachable", error_type=type(error).__name__)
                if is_last:
                    raise LlmError("llm_unavailable") from None
            else:
                if response.status_code not in _RETRY_STATUS or is_last:
                    return response
                asked = response.headers.get("retry-after", "")
                if asked.isdigit():
                    # A long wait means a used-up quota. Trying again would not help.
                    if int(asked) > MAX_WAIT_SECONDS:
                        return response
                    wait = max(wait, float(asked))
            await asyncio.sleep(min(wait, MAX_WAIT_SECONDS))
            wait *= 2
        raise AssertionError("unreachable")

    def _read(self, response: httpx.Response) -> LlmReply:
        status = response.status_code
        if status != 200:
            # The body can repeat our prompt, so only the status is logged.
            log.warning("llm_error", provider=self.provider, model=self.model, status=status)
            code = {401: "llm_auth", 403: "llm_auth", 404: "llm_model_not_found"}.get(status)
            if code is None:
                code = "llm_rate_limited" if status == 429 else "llm_unavailable"
                if 400 <= status < 429:
                    code = "llm_bad_request"
            raise LlmError(code)
        try:
            return self._reply(response.json())
        except (ValueError, KeyError, IndexError, TypeError):
            raise LlmError("llm_bad_reply") from None


class AnthropicClient(HttpLlmClient):
    provider = "anthropic"

    def _headers(self, api_key: str | None) -> dict[str, str]:
        return {"x-api-key": api_key or "", "anthropic-version": "2026-10-21"}

    def _request(self, request: LlmRequest) -> tuple[str, dict[str, Any]]:
        return "v1/messages", {
            "model": self.model,
            "max_tokens": request.max_tokens,
            "system": request.system,
            "messages": [{"role": m.role, "content": m.text} for m in request.messages],
            "output_config": {"format": {"type": "json_schema", "schema": request.schema}},
        }

    def _reply(self, data: dict[str, Any]) -> LlmReply:
        if data["stop_reason"] == "refusal":
            raise LlmError("llm_refused")
        if data["stop_reason"] != "end_turn":
            raise LlmError("llm_bad_reply")
        text = next(block["text"] for block in data["content"] if block["type"] == "text")
        usage = data.get("usage", {})
        return LlmReply(text, usage.get("input_tokens"), usage.get("output_tokens"))


class GeminiClient(HttpLlmClient):
    provider = "gemini"

    def _headers(self, api_key: str | None) -> dict[str, str]:
        return {"x-goog-api-key": api_key or ""}

    def _request(self, request: LlmRequest) -> tuple[str, dict[str, Any]]:
        roles = {"user": "user", "assistant": "model"}
        text_format = {"mimeType": "APPLICATION_JSON", "schema": request.schema}
        return f"v1beta/models/{self.model}:generateContent", {
            "systemInstruction": {"parts": [{"text": request.system}]},
            "contents": [
                {"role": roles[m.role], "parts": [{"text": m.text}]} for m in request.messages
            ],
            "generationConfig": {
                "maxOutputTokens": request.max_tokens,
                "responseFormat": {"text": text_format},
            },
        }

    def _reply(self, data: dict[str, Any]) -> LlmReply:
        if data.get("promptFeedback", {}).get("blockReason"):
            raise LlmError("llm_refused")
        candidate = data["candidates"][0]
        if candidate["finishReason"] in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST"):
            raise LlmError("llm_refused")
        if candidate["finishReason"] != "STOP":
            raise LlmError("llm_bad_reply")
        parts = candidate["content"]["parts"]
        text = "".join(part["text"] for part in parts if not part.get("thought"))
        usage = data.get("usageMetadata", {})
        output = usage.get("candidatesTokenCount")
        if output is not None:
            # Thinking tokens are billed as output too.
            output += usage.get("thoughtsTokenCount") or 0
        return LlmReply(text, usage.get("promptTokenCount"), output)


class OpenAiCompatibleClient(HttpLlmClient):
    provider = "openai_compatible"

    def __init__(
        self,
        *,
        temperature: float | None = None,
        reasoning_effort: str | None = None,
        **options: Any,
    ) -> None:
        super().__init__(**options)
        self._extra: dict[str, Any] = {}
        if temperature is not None:
            self._extra["temperature"] = temperature
        if reasoning_effort:
            self._extra["reasoning_effort"] = reasoning_effort

    def _headers(self, api_key: str | None) -> dict[str, str]:
        # A local Ollama needs no key.
        return {"Authorization": f"Bearer {api_key}"} if api_key else {}

    def _request(self, request: LlmRequest) -> tuple[str, dict[str, Any]]:
        messages = [{"role": "system", "content": request.system}]
        messages += [{"role": m.role, "content": m.text} for m in request.messages]
        json_schema = {"name": request.schema_name, "strict": True, "schema": request.schema}
        return "chat/completions", {
            "model": self.model,
            "messages": messages,
            "response_format": {"type": "json_schema", "json_schema": json_schema},
            **self._extra,
        }

    def _reply(self, data: dict[str, Any]) -> LlmReply:
        choice = data["choices"][0]
        if choice["message"].get("refusal"):
            raise LlmError("llm_refused")
        if choice.get("finish_reason") not in ("stop", None):
            raise LlmError("llm_bad_reply")
        text = choice["message"]["content"]
        if not isinstance(text, str):
            raise LlmError("llm_bad_reply")
        usage = data.get("usage") or {}
        return LlmReply(text, usage.get("prompt_tokens"), usage.get("completion_tokens"))


def missing_settings(settings: Settings) -> list[str]:
    """Names of settings that still need a value."""
    if settings.llm_provider is None:
        return ["LLM_PROVIDER", "LLM_MODEL"]
    missing = [] if settings.llm_model else ["LLM_MODEL"]
    if settings.llm_provider == "openai_compatible":
        if not settings.llm_base_url:
            missing.append("LLM_BASE_URL")
    elif settings.llm_api_key is None:
        missing.append("LLM_API_KEY")
    return missing


def create_llm(settings: Settings) -> LlmClient | None:
    """Build the configured provider, or return None. We never make up AI answers."""
    if missing_settings(settings) or not settings.llm_model:
        return None
    key = settings.llm_api_key.get_secret_value() if settings.llm_api_key else None
    options: dict[str, Any] = {
        "model": settings.llm_model,
        "api_key": key,
        "timeout_seconds": settings.llm_timeout_seconds,
    }
    match settings.llm_provider:
        case "anthropic":
            url = settings.llm_base_url or "https://api.anthropic.com"
            return AnthropicClient(base_url=url, **options)
        case "gemini":
            url = settings.llm_base_url or "https://generativelanguage.googleapis.com"
            return GeminiClient(base_url=url, **options)
        case _:
            return OpenAiCompatibleClient(
                base_url=settings.llm_base_url or "",
                temperature=settings.llm_temperature,
                reasoning_effort=settings.llm_reasoning_effort,
                **options,
            )
