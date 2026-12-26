"""Decide whether two query results say the same thing."""

import re
from collections.abc import Iterator
from typing import Any

Rows = list[list[Any]]


def _normal(value: Any) -> tuple[int, Any]:
    """Make different spellings of one value equal. Returns (type rank, value)."""
    if value is None:
        return (0, "")
    if isinstance(value, bool):
        return (1, str(value).lower())
    if isinstance(value, int | float):
        return (2, float(value))
    text = str(value).strip()
    if re.fullmatch(r"-?\d+(\.\d+)?", text):
        return (2, float(text))
    if match := re.fullmatch(
        r"(\d{4}-\d{2})(-\d{2})?(?:[T ]00:00(?::00)?(?:Z|[+-]00:?00)?)?", text
    ):
        return (3, match[1] + (match[2] or "-01"))
    return (3, text)


def _equal(a: tuple[int, Any], b: tuple[int, Any]) -> bool:
    if a[0] != b[0]:
        return False
    if a[0] == 2:
        # Allows rounding to two decimals, not more.
        return bool(abs(a[1] - b[1]) <= max(0.0051, abs(a[1]) * 1e-9))
    return bool(a[1] == b[1])


def _rows_match(
    expected: list[tuple[Any, ...]], actual: list[tuple[Any, ...]], ordered: bool
) -> bool:
    if not ordered:
        expected, actual = sorted(expected, key=_sort_key), sorted(actual, key=_sort_key)
    return all(
        all(_equal(a, b) for a, b in zip(row, other, strict=True))
        for row, other in zip(expected, actual, strict=True)
    )


def _sort_key(row: tuple[tuple[int, Any], ...]) -> tuple[Any, ...]:
    # Text first, so tiny rounding differences do not change the order of labelled rows.
    texts = tuple(v[1] for v in row if v[0] != 2)
    return (tuple(str(t) for t in texts), tuple(round(v[1], 1) for v in row if v[0] == 2))


def same_result(expected: Rows, actual: Rows, *, ordered: bool) -> bool:
    """True if `actual` holds the expected columns, in any order and with any names.

    Extra columns are fine. Extra or missing rows are not.
    """
    if len(expected) != len(actual):
        return False
    if not expected:
        return True
    wanted = [[_normal(cell) for cell in column] for column in zip(*expected, strict=True)]
    found = [[_normal(cell) for cell in column] for column in zip(*actual, strict=True)]
    if len(found) < len(wanted):
        return False

    def fits(column: int, candidate: int) -> bool:
        left, right = [(c,) for c in wanted[column]], [(c,) for c in found[candidate]]
        return _rows_match(left, right, ordered)

    options = [[i for i in range(len(found)) if fits(c, i)] for c in range(len(wanted))]
    target = list(zip(*wanted, strict=True))
    return any(
        _rows_match(target, list(zip(*(found[i] for i in pick), strict=True)), ordered)
        for pick in _picks(options)
    )


def _picks(options: list[list[int]], used: tuple[int, ...] = ()) -> Iterator[tuple[int, ...]]:
    if len(used) == len(options):
        yield used
        return
    for index in options[len(used)]:
        if index not in used:
            yield from _picks(options, (*used, index))
