"""Numbers that we compute ourselves, so nobody has to trust the model's arithmetic."""

import re
from dataclasses import dataclass
from typing import Any

MAX_MEASURES = 3
# Adding up averages or percentages gives a number that means nothing.
_NOT_ADDITIVE = re.compile(
    r"(^|_)(avg|average|mean|median|rate|ratio|pct|percent|percentage|share|margin|price|cost|"
    r"rank|place|year|month|quarter|week|day|growth|change|min|max|running|cumulative)(_|$)"
)


@dataclass(frozen=True)
class Fact:
    label: str
    value: float
    unit: str = ""

    def text(self) -> str:
        return f"{self.label}: {format_number(self.value)}{self.unit}"


def format_number(value: float) -> str:
    rounded = round(value, 2)
    return f"{rounded:,.0f}" if rounded == int(rounded) else f"{rounded:,.2f}"


def is_identifier(name: str) -> bool:
    return name.lower() == "id" or name.lower().endswith("_id")


def is_additive(name: str) -> bool:
    return not _NOT_ADDITIVE.search(name.lower())


def is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def readable(name: str) -> str:
    return name.replace("_", " ").strip()


def compute_facts(
    columns: list[dict[str, str]], rows: list[list[Any]], is_truncated: bool
) -> list[Fact]:
    facts = [Fact("rows returned", len(rows))]
    measures = [
        i for i, c in enumerate(columns) if c["kind"] == "number" and not is_identifier(c["name"])
    ][:MAX_MEASURES]
    labels = [i for i in range(len(columns)) if i not in measures]
    label_index = next((i for i in labels if not is_identifier(columns[i]["name"])), None)
    is_time = label_index is not None and columns[label_index]["kind"] in ("date", "datetime")

    for index in measures:
        name = readable(columns[index]["name"])
        points = [(row, row[index]) for row in rows if is_number(row[index])]
        if len(points) < 2:
            continue
        values = [value for _, value in points]
        # With rows cut off, a total would look complete when it is not.
        if is_additive(columns[index]["name"]) and not is_truncated:
            total = sum(values)
            facts += [Fact(f"total {name}", total), Fact(f"average {name}", total / len(values))]
            if total and min(values) >= 0 and max(values) != total:
                share = 100 * max(values) / total
                facts.append(Fact(f"largest {name} as a share of the total", share, "%"))
        if label_index is None:
            continue
        for word, (row, value) in (
            ("highest", max(points, key=lambda point: point[1])),
            ("lowest", min(points, key=lambda point: point[1])),
        ):
            facts.append(Fact(f"{word} {name} ({str(row[label_index])[:60]})", value))
        if is_time and not is_truncated:
            facts += _change(name, sorted(points, key=lambda p: str(p[0][label_index])))
    return facts


def _change(name: str, points: list[tuple[list[Any], Any]]) -> list[Fact]:
    first, last = points[0][1], points[-1][1]
    facts = [Fact(f"change in {name} from first to last", last - first)]
    if first > 0:
        facts.append(
            Fact(f"change in {name} from first to last", 100 * (last - first) / first, "%")
        )
    return facts
