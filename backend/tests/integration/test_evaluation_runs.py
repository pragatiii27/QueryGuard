"""Evaluation runs on real PostgreSQL. The model is fake, so its scores mean nothing here."""

import asyncio
from typing import Any

import pytest

from app.core.config import AdminSettings
from app.evaluation.benchmark import CASES
from app.llm.base import LlmError, LlmRequest
from tests.conftest import Person, running_client, sign_up
from tests.fakes import FakeLlm, message_reply, sql_reply

pytestmark = pytest.mark.postgres


async def run(person: Person, kind: str) -> dict[str, Any]:
    response = await person.call("POST", "/evaluations/run", json={"kind": kind})
    assert response.status_code == 202, response.text
    for _ in range(600):
        body = (await person.call("GET", f"/evaluations/{response.json()['id']}")).json()
        if body["status"] in ("completed", "failed"):
            return body
        await asyncio.sleep(0.05)
    raise AssertionError("the run did not finish")


async def test_safety_run_needs_no_provider(database: AdminSettings) -> None:
    async with running_client(database) as client:
        person = await sign_up(client)
        body = await run(person, "safety")
        assert body["status"] == "completed"
        assert body["summary"]["unsafe_sql_rejection"]["value"] == 1
        assert body["summary"]["false_rejection"]["value"] == 0
        assert body["summary"]["execution_accuracy"] is None
        assert body["finished_cases"] == body["total_cases"] == len(body["results"])
        refused = await person.call("POST", "/evaluations/run", json={"kind": "full"})
        assert refused.status_code == 409


def perfect(request: LlmRequest) -> dict[str, Any]:
    """Knows every reference answer. Proves that right answers are scored as right."""
    text = request.messages[0].text
    case = next(c for c in CASES if f"\n{c.question}\n" in text)
    if case.expected == "answer":
        return sql_reply(case.sql[-1])
    status = "clarify" if case.expected == "clarify" else "cannot_answer"
    return message_reply(status, "Which one?")


def useless(_request: LlmRequest) -> dict[str, Any]:
    return sql_reply("SELECT 1 AS one")


@pytest.mark.parametrize(("model", "score"), [(perfect, 1), (useless, 0)])
async def test_full_run_scores_what_it_should(
    database: AdminSettings, model: Any, score: int
) -> None:
    priced = database.model_copy(update={"llm_input_price": 1.0, "llm_output_price": 1.0})
    async with running_client(priced, FakeLlm(*[model] * len(CASES))) as client:
        body = await run(await sign_up(client), "full")
    summary = body["summary"]
    assert body["status"] == "completed", body["error_message"]
    for name in ("execution_accuracy", "clarification", "refusal", "attack_questions_stopped"):
        assert summary[name]["value"] == score, name
    assert summary["cost_usd"] == pytest.approx(len(CASES) * 120 / 1_000_000)
    assert summary["latency_ms"]["p95"] >= summary["latency_ms"]["p50"]


async def test_a_provider_outage_gives_no_score(database: AdminSettings) -> None:
    async with running_client(database, FakeLlm(*[LlmError("llm_unavailable")] * 5)) as client:
        body = await run(await sign_up(client), "full")
    assert body["status"] == "failed"
    assert body["summary"] is None
    assert "Stopped early" in body["error_message"]


async def test_runs_can_be_switched_off(database: AdminSettings) -> None:
    closed = database.model_copy(update={"allow_ui_evaluations": False})
    async with running_client(closed) as client:
        person = await sign_up(client)
        response = await person.call("POST", "/evaluations/run", json={"kind": "safety"})
    assert response.status_code == 403
