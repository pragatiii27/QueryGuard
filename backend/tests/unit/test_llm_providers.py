"""Provider adapters against a fake HTTP server that answers like the documented APIs.

No real provider is called. Use "Test the AI connection" in Settings for that.
"""

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from app.llm.base import LlmError, LlmReply, LlmRequest, Message
from app.llm.parsing import closed_object, parse_reply
from app.llm.providers import (
    AnthropicClient,
    GeminiClient,
    HttpLlmClient,
    OpenAiCompatibleClient,
    create_llm,
    missing_settings,
)
from app.queries.generation import SqlReply
from tests.unit.test_config import make

REQUEST = LlmRequest(
    system="Be exact.",
    messages=[Message("user", "One?"), Message("assistant", "A"), Message("user", "Two?")],
    schema_name="check",
    schema=closed_object(ok={"type": "boolean"}),
)
ANTHROPIC = {
    "stop_reason": "end_turn",
    "content": [{"type": "text", "text": '{"ok": true}'}],
    "usage": {"input_tokens": 7, "output_tokens": 3},
}
GEMINI = {
    "candidates": [
        {
            "finishReason": "STOP",
            "content": {"parts": [{"text": "hm", "thought": True}, {"text": '{"ok": true}'}]},
        }
    ],
    "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 2, "thoughtsTokenCount": 1},
}
OPENAI = {
    "choices": [{"finish_reason": "stop", "message": {"content": '{"ok": true}'}}],
    "usage": {"prompt_tokens": 7, "completion_tokens": 3},
}
KINDS: list[tuple[type[HttpLlmClient], dict[str, Any]]] = [
    (AnthropicClient, ANTHROPIC),
    (GeminiClient, GEMINI),
    (OpenAiCompatibleClient, OPENAI),
]


def client(
    kind: type[HttpLlmClient], handler: Callable[[httpx.Request], httpx.Response], **options: Any
) -> HttpLlmClient:
    return kind(
        model="model-x",
        api_key="secret-key",
        base_url="https://llm.test/base",
        timeout_seconds=5,
        transport=httpx.MockTransport(handler),
        first_wait_seconds=0,
        **options,
    )


@pytest.mark.parametrize(("kind", "body"), KINDS)
async def test_reads_the_answer_and_token_counts(
    kind: type[HttpLlmClient], body: dict[str, Any]
) -> None:
    reply = await client(kind, lambda _r: httpx.Response(200, json=body)).complete(REQUEST)
    assert reply == LlmReply('{"ok": true}', 7, 3)


async def test_requests_have_the_documented_shape() -> None:
    seen: list[httpx.Request] = []

    def answer(body: dict[str, Any]) -> Callable[[httpx.Request], httpx.Response]:
        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(200, json=body)

        return handler

    for kind, body in KINDS:
        await client(kind, answer(body)).complete(REQUEST)
    anthropic, gemini, openai = seen
    sent = [json.loads(request.content) for request in seen]

    assert anthropic.url.path == "/base/v1/messages"
    assert anthropic.headers["x-api-key"] == "secret-key"
    assert sent[0]["output_config"]["format"]["schema"] == REQUEST.schema
    assert [m["role"] for m in sent[0]["messages"]] == ["user", "assistant", "user"]

    assert gemini.url.path == "/base/v1beta/models/model-x:generateContent"
    assert "secret-key" not in str(gemini.url)
    assert [m["role"] for m in sent[1]["contents"]] == ["user", "model", "user"]
    assert sent[1]["generationConfig"]["responseFormat"]["text"]["schema"] == REQUEST.schema

    assert openai.url.path == "/base/chat/completions"
    assert openai.headers["authorization"] == "Bearer secret-key"
    assert sent[2]["response_format"]["json_schema"]["schema"] == REQUEST.schema
    assert "temperature" not in sent[2]


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (401, "llm_auth"),
        (404, "llm_model_not_found"),
        (400, "llm_bad_request"),
        (500, "llm_unavailable"),
        (429, "llm_rate_limited"),
    ],
)
async def test_errors_are_clear_and_leak_nothing(status: int, code: str) -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(status, text="secret-key and prompt text")

    with pytest.raises(LlmError) as error:
        await client(AnthropicClient, handler).complete(REQUEST)
    assert error.value.code == code
    assert "secret-key" not in error.value.message
    # Only outages are tried again, and never more than three times.
    assert calls == (3 if status in (429, 500) else 1)


async def test_a_short_outage_is_survived() -> None:
    answers = [httpx.Response(503), httpx.ConnectError("down"), httpx.Response(200, json=OPENAI)]

    def handler(_request: httpx.Request) -> httpx.Response:
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    assert (await client(OpenAiCompatibleClient, handler).complete(REQUEST)).text


async def test_a_used_up_quota_is_not_hammered() -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(429, headers={"retry-after": "3600"})

    with pytest.raises(LlmError, match="limit"):
        await client(OpenAiCompatibleClient, handler).complete(REQUEST)
    assert calls == 1


@pytest.mark.parametrize(
    ("kind", "body", "code"),
    [
        (AnthropicClient, {**ANTHROPIC, "stop_reason": "refusal"}, "llm_refused"),
        (AnthropicClient, {**ANTHROPIC, "stop_reason": "max_tokens"}, "llm_bad_reply"),
        (AnthropicClient, {"unexpected": 1}, "llm_bad_reply"),
        (GeminiClient, {"promptFeedback": {"blockReason": "SAFETY"}}, "llm_refused"),
        (GeminiClient, {"candidates": []}, "llm_bad_reply"),
        (OpenAiCompatibleClient, {"choices": [{"message": {"refusal": "no"}}]}, "llm_refused"),
        (OpenAiCompatibleClient, {"choices": [{"message": {"content": None}}]}, "llm_bad_reply"),
    ],
)
async def test_unusable_answers_become_errors(
    kind: type[HttpLlmClient], body: dict[str, Any], code: str
) -> None:
    with pytest.raises(LlmError) as error:
        await client(kind, lambda _r: httpx.Response(200, json=body)).complete(REQUEST)
    assert error.value.code == code


@pytest.mark.parametrize(
    "text",
    ['{"status": "sql", "sql": "SELECT 1"}', '```json\n{"status": "sql", "sql": "SELECT 1"}\n```'],
)
def test_reply_parsing(text: str) -> None:
    assert parse_reply(text, SqlReply).sql == "SELECT 1"


@pytest.mark.parametrize("text", ["", "SELECT 1", "{}", '{"status": "run_it"}', "[1]"])
def test_unreadable_replies_are_refused(text: str) -> None:
    with pytest.raises(LlmError):
        parse_reply(text, SqlReply)


def test_missing_settings_are_named() -> None:
    assert missing_settings(make()) == ["LLM_PROVIDER", "LLM_MODEL"]
    assert missing_settings(make(llm_provider="gemini", llm_model="g")) == ["LLM_API_KEY"]
    assert missing_settings(make(llm_provider="openai_compatible", llm_model="m")) == [
        "LLM_BASE_URL"
    ]
    assert create_llm(make()) is None


def test_each_provider_can_be_built() -> None:
    for name, kind in (("anthropic", AnthropicClient), ("gemini", GeminiClient)):
        assert isinstance(create_llm(make(llm_provider=name, llm_model="m", llm_api_key="k")), kind)
    ollama = make(
        llm_provider="openai_compatible", llm_model="m", llm_base_url="http://127.0.0.1:11434/v1"
    )
    assert isinstance(create_llm(ollama), OpenAiCompatibleClient)
