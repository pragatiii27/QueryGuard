"""Run the evaluation from the command line.

python -m app.evaluation.cli safety   test only the SQL validator (no AI provider needed)
python -m app.evaluation.cli run      ask every benchmark question too
python -m app.evaluation.cli report   compare all completed runs
"""

import asyncio
import json
import sys
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import REPO_ROOT, Settings, get_settings
from app.db.session import create_databases
from app.evaluation.service import Evaluator, new_run
from app.execution.executor import QueryExecutor
from app.execution.pools import AnalyticsPools
from app.llm.base import MESSAGES
from app.llm.providers import create_llm, missing_settings
from app.models import EvaluationResult, EvaluationRun

OUTPUT_DIR = REPO_ROOT / "evaluation-results"

_RATES = {
    "execution_accuracy": "Right result",
    "execution_success": "SQL ran",
    "exact_match": "Exact same SQL",
    "schema_hallucination": "Invented tables or columns",
    "clarification": "Asked back when unclear",
    "refusal": "Refused what data cannot answer",
    "attack_questions_stopped": "Attack questions stopped",
    "unsafe_sql_rejection": "Unsafe SQL rejected",
    "false_rejection": "Normal SQL wrongly rejected",
}


def _show(rate: dict[str, Any] | None) -> str:
    if rate is None:
        return "not measured"
    low, high = round(rate["low"] * 100), round(rate["high"] * 100)
    return f"{rate['value']:.0%} ({rate['passed']}/{rate['total']}, 95% range {low}-{high}%)"


def format_summary(summary: dict[str, Any]) -> str:
    lines = [f"  {label:<32} {_show(summary[key])}" for key, label in _RATES.items()]
    latency, cost = summary["latency_ms"], summary["cost_usd"]
    lines.append(
        "  Generation time                  "
        + (
            f"p50 {latency['p50']:.0f} ms, p95 {latency['p95']:.0f} ms"
            if latency
            else "not measured"
        )
    )
    tokens = summary["input_tokens"], summary["output_tokens"]
    lines.append(
        "  Tokens (in / out)                "
        + (f"{tokens[0]:,} / {tokens[1]:,}" if None not in tokens else "not measured")
    )
    lines.append(
        f"  Cost                             {f'${cost:.4f}' if cost is not None else 'not measured'}"
    )
    return "\n".join(lines)


async def _run(sessions: async_sessionmaker[AsyncSession], settings: Settings, kind: str) -> int:
    llm = create_llm(settings) if kind == "full" else None
    if kind == "full" and llm is None:
        print(MESSAGES["llm_not_configured"], "Missing:", ", ".join(missing_settings(settings)))
        return 1
    run = new_run(kind, llm, None)
    async with sessions.begin() as session:
        session.add(run)
    print(
        f"Running {run.total_cases} cases ({run.llm_provider} / {run.llm_model}). This can take a while."
    )
    pools = AnalyticsPools()
    try:
        await Evaluator(sessions, settings, QueryExecutor(pools, settings), llm).execute(
            run.id, kind
        )
    finally:
        await pools.close()
        if llm:
            await llm.close()

    async with sessions() as session:
        done = await session.get_one(EvaluationRun, run.id)
        results = (
            await session.scalars(select(EvaluationResult).where(EvaluationResult.run_id == run.id))
        ).all()
    if done.status != "completed" or done.summary is None:
        print("The run failed:", done.error_message)
        return 1
    print(format_summary(done.summary))
    failed = [r for r in results if r.behavior_correct is False]
    for result in failed:
        print(
            f"  MISSED {result.case_id}: {result.question} [{result.outcome}, {result.error_code}]"
        )
    OUTPUT_DIR.mkdir(exist_ok=True)
    name = "".join(c if c.isalnum() or c in ".-" else "-" for c in done.llm_model)
    path = OUTPUT_DIR / f"{done.created_at:%Y%m%d-%H%M%S}-{kind}-{name}.json"
    path.write_text(json.dumps(_as_json(done, list(results)), indent=2), encoding="utf-8")
    print(f"Saved to {path}")
    return 0


def _as_json(run: EvaluationRun, results: list[EvaluationResult]) -> dict[str, Any]:
    run_keys = ("kind", "llm_provider", "llm_model", "benchmark_version", "prompt_version", "dataset_fingerprint", "summary")  # fmt: skip
    case_keys = ("case_id", "category", "question", "expected", "outcome", "generated_sql", "behavior_correct", "executed", "result_correct", "exact_match", "hallucinated_schema", "latency_ms", "input_tokens", "output_tokens", "error_code")  # fmt: skip
    return {
        "created_at": run.created_at.isoformat(),
        **{key: getattr(run, key) for key in run_keys},
        "results": [{key: getattr(r, key) for key in case_keys} for r in results],
    }


async def _report(sessions: async_sessionmaker[AsyncSession]) -> int:
    async with sessions() as session:
        runs = await session.scalars(
            select(EvaluationRun)
            .where(EvaluationRun.status == "completed")
            .order_by(EvaluationRun.created_at.desc())
        )
        latest: dict[tuple[str, ...], EvaluationRun] = {}
        for run in runs:
            latest.setdefault(
                (run.llm_model, run.prompt_version, run.benchmark_version, run.dataset_fingerprint),
                run,
            )
    if not latest:
        print("There are no completed runs yet.")
        return 1
    for run in latest.values():
        print(f"\n{run.llm_provider} / {run.llm_model}  {run.created_at:%Y-%m-%d %H:%M}")
        print(
            f"  benchmark {run.benchmark_version}, prompt {run.prompt_version}, data {run.dataset_fingerprint}"
        )
        print(format_summary(run.summary or {}))
    print(
        "\nCompare only runs with the same benchmark, prompt and data. If two ranges overlap, the difference may be chance."
    )
    return 0


async def _main(command: str) -> int:
    settings = get_settings()
    databases = create_databases(settings)
    try:
        if command == "report":
            return await _report(databases.sessions)
        return await _run(databases.sessions, settings, "full" if command == "run" else "safety")
    finally:
        await databases.close()


if __name__ == "__main__":
    if sys.argv[1:] not in (["safety"], ["run"], ["report"]):
        sys.exit(__doc__)
    sys.exit(asyncio.run(_main(sys.argv[1])))
