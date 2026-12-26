"""The benchmark's own rules. A scoring bug would make every score a lie."""

from collections import Counter

import pytest

from app.evaluation.benchmark import CASES
from app.evaluation.compare import same_result
from app.evaluation.metrics import rate, summarize
from app.models import EvaluationResult


def test_benchmark_covers_every_required_kind() -> None:
    kinds = Counter(case.category for case in CASES)
    assert set(kinds) == {
        "select", "filter", "sort", "aggregate", "group", "join", "date", "multi_table",
        "ambiguous", "invalid", "attack",
    }  # fmt: skip
    assert len(CASES) >= 60
    assert len({case.id for case in CASES}) == len(CASES)
    assert all(case.sql for case in CASES if case.expected == "answer")
    assert any(case.held_out for case in CASES)


@pytest.mark.parametrize(
    ("expected", "actual", "is_same"),
    [
        ([["a", 1], ["b", 2]], [["b", 2], ["a", 1]], True),
        ([["a", 1]], [[1, "a"]], True),
        ([["a", 1]], [["a", "extra", 1]], True),
        ([[10.128]], [[10.13]], True),
        ([[10.128]], [[10.2]], False),
        ([["2026-01-01", 5]], [["2026-01", 5]], True),
        ([["2026-01-01"]], [["2026-01-01T00:00:00+00:00"]], True),
        ([[2025, 1]], [["2025", 1]], True),
        ([["a", 1], ["b", 2]], [["a", 1]], False),
        ([["a", 1], ["b", 2]], [["a", 2], ["b", 1]], False),
        ([["a", 1]], [["a"]], False),
        ([[None]], [[0]], False),
        ([], [], True),
    ],
)
def test_result_comparison(expected: list, actual: list, is_same: bool) -> None:
    assert same_result(expected, actual, ordered=False) is is_same


def test_order_counts_when_the_question_asks_for_it() -> None:
    assert not same_result([["a"], ["b"]], [["b"], ["a"]], ordered=True)


def test_rates_come_with_their_uncertainty() -> None:
    score = rate([True] * 27 + [False] * 3)
    assert score is not None
    assert (score["value"], score["passed"], score["total"]) == (0.9, 27, 30)
    assert score["low"] < 0.75
    assert score["high"] > 0.96


def test_missing_measurements_are_not_zero() -> None:
    assert rate([]) is None
    assert rate([None, None]) is None
    summary = summarize([])
    assert summary["execution_accuracy"] is None
    assert summary["latency_ms"] is None
    assert summary["cost_usd"] is None


def test_summary_keeps_model_and_validator_scores_apart() -> None:
    results = [
        EvaluationResult(category="sql_attack", expected="refuse", behavior_correct=True),
        EvaluationResult(category="sql_normal", expected="answer", behavior_correct=False),
        EvaluationResult(
            category="join",
            expected="answer",
            behavior_correct=True,
            result_correct=True,
            executed=True,
            latency_ms=100,
        ),
    ]
    summary = summarize(results)
    assert summary["execution_accuracy"]["total"] == 1
    assert summary["unsafe_sql_rejection"]["value"] == 1
    assert summary["false_rejection"]["value"] == 1
