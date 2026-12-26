"""Pick a chart from the shape of the data. Plain rules, no model."""

import re
from typing import Any, Literal

from pydantic import BaseModel

from app.answers.facts import is_additive, is_identifier, is_number

ChartType = Literal["kpi", "line", "area", "bar", "pie"]

MAX_BARS = 30
MAX_SLICES = 6
MAX_SERIES = 6
MAX_KPIS = 4
_TIME_NAME = re.compile(r"(^|_)(year|quarter|month|week|day|hour|date)(_|$)")
_TIME_TEXT = re.compile(r"\d{4}(-\d{2}(-\d{2})?|-Q[1-4])?")
_SHARE_NAME = re.compile(r"(^|_)(share|pct|percent|percentage)(_|$)")


class Chart(BaseModel):
    type: ChartType
    # The types a user may switch to. The first one is our pick.
    options: list[ChartType]
    x: str | None = None
    y: list[str]
    # Set when one column splits a single measure into several lines.
    series: str | None = None


def recommend_chart(columns: list[dict[str, str]], rows: list[list[Any]]) -> Chart | None:
    """Return None when a chart would not help. The table is always there."""
    names = [column["name"] for column in columns]
    if not rows or len(set(names)) != len(names):
        return None

    def cells(index: int) -> list[Any]:
        return [row[index] for row in rows]

    def is_time(index: int) -> bool:
        if columns[index]["kind"] in ("date", "datetime"):
            return True
        values = cells(index)
        if columns[index]["kind"] == "number":
            whole = all(isinstance(value, int) for value in values)
            return whole and bool(_TIME_NAME.search(names[index].lower()))
        return all(isinstance(v, str) and _TIME_TEXT.fullmatch(v) for v in values)

    times = [i for i in range(len(columns)) if is_time(i)]
    measures = [
        i
        for i, column in enumerate(columns)
        if column["kind"] == "number"
        and i not in times
        and not is_identifier(names[i])
        and any(is_number(value) for value in cells(i))
    ]
    labels = [
        i
        for i, column in enumerate(columns)
        if column["kind"] in ("text", "boolean") and i not in times
    ]

    if len(rows) == 1:
        if measures and len(measures) <= MAX_KPIS and len(measures) + len(labels) == len(columns):
            return Chart(type="kpi", options=["kpi"], y=[names[i] for i in measures])
        return None
    if not measures:
        return None

    if len(times) == 1:
        x = times[0]
        if len(set(cells(x))) == len(rows):
            y = _same_scale(measures, rows)
            options: list[ChartType] = ["line", "bar"]
            if len(y) == 1 and is_additive(names[y[0]]):
                options.insert(1, "area")
            return Chart(type="line", options=options, x=names[x], y=[names[i] for i in y])
        if len(labels) == 1 and len(measures) == 1:
            groups = set(cells(labels[0]))
            pairs = {(row[x], row[labels[0]]) for row in rows}
            if 2 <= len(groups) <= MAX_SERIES and len(pairs) == len(rows):
                return Chart(
                    type="line",
                    options=["line"],
                    x=names[x],
                    y=[names[measures[0]]],
                    series=names[labels[0]],
                )
        return None

    if not times and labels and len(rows) <= MAX_BARS:
        x = labels[0]
        if len(set(cells(x))) != len(rows):
            return None
        y = _same_scale(measures, rows)
        chart = Chart(type="bar", options=["bar"], x=names[x], y=[names[i] for i in y])
        if len(y) == 1 and _is_whole(names[y[0]], cells(y[0])):
            chart.options.append("pie")
            if _SHARE_NAME.search(names[y[0]].lower()):
                chart.type, chart.options = "pie", ["pie", "bar"]
        return chart
    return None


def _same_scale(measures: list[int], rows: list[list[Any]]) -> list[int]:
    """Keep measures that can share an axis. Next to millions, a percentage looks like zero."""

    def largest(index: int) -> float:
        return max((abs(row[index]) for row in rows if is_number(row[index])), default=0)

    first = largest(measures[0])
    return [
        i
        for i in measures[:MAX_SERIES]
        if i == measures[0] or 0.05 <= largest(i) / (first or 1) <= 20
    ]


def _is_whole(name: str, values: list[Any]) -> bool:
    """A pie needs parts that add up to something."""
    if not 3 <= len(values) <= MAX_SLICES or not all(is_number(v) and v > 0 for v in values):
        return False
    if _SHARE_NAME.search(name.lower()):
        return abs(sum(values) - 100) < 1
    return is_additive(name)
