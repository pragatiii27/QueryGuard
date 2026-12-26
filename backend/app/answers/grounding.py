"""Check that every number in a text really comes from the data.

A prompt can ask a model not to invent numbers. This checks that it did not. It looks at
digits only. It cannot tell if true numbers are used to say something untrue.
"""

import re
from collections.abc import Iterable
from typing import Any

from app.answers.facts import Fact, is_number

_NUMBER = re.compile(
    r"(?<![\w.])[-\u2212]?[$€£₹]?\d+(?:,\d{2,3})*(?:\.\d+)?"
    r"(?:\s?(?:thousand|million|billion|[kKmMbB])\b)?"
)
_SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "billion": 1e9}
# "The top 3" and "both of the 2 regions" are counting words, not statistics.
_SMALL_COUNT = 10


def _parse(token: str) -> tuple[float, float]:
    """Return the value and how far off it may be because of rounding."""
    match = re.search(r"([\d,]+(?:\.(\d+))?)\s?([A-Za-z]*)", token)
    assert match  # noqa: S101 - the pattern above guarantees it
    digits, decimals, unit = match.groups()
    scale = _SCALE.get(unit.lower(), 1.0)
    value = float(digits.replace(",", "")) * scale
    return value, 0.5 * 10 ** -len(decimals or "") * scale + 1e-9


def _numbers_in(text: str) -> Iterable[float]:
    # Dates such as 2026-03-01 count as three separate numbers here.
    for token in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", text):
        yield float(token.replace(",", ""))


def unsupported_numbers(
    text: str, question: str, rows: list[list[Any]], facts: list[Fact]
) -> list[str]:
    """Return the numbers in `text` that are not in the question, the rows or the facts."""
    known = {abs(fact.value) for fact in facts} | set(_numbers_in(question))
    for fact in facts:
        known |= set(_numbers_in(fact.label))
    for row in rows:
        for cell in row:
            if is_number(cell):
                known.add(abs(float(cell)))
            elif isinstance(cell, str):
                known |= set(_numbers_in(cell))
    ordered = sorted(known)

    def is_known(token: str) -> bool:
        value, tolerance = _parse(token)
        if value <= min(_SMALL_COUNT, len(rows)) and value == int(value):
            return True
        return any(abs(value - candidate) <= tolerance for candidate in ordered)

    # Read ISO dates piece by piece, so "2026-03-01" is not taken for negative numbers.
    plain = re.sub(r"\b(\d{4})-(\d{1,2})(?:-(\d{1,2}))?\b", r"\1 \2 \3", text)
    return [t.strip() for t in _NUMBER.findall(plain) if not is_known(t)]
