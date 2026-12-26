"""The demo data must be repeatable and make business sense."""

from collections import Counter, defaultdict
from decimal import Decimal

import pytest

from app.devtools.demo_data import COLUMNS, DemoData, generate

# A change here means every stored evaluation result is out of date.
# If you change the data on purpose, update this value and the benchmark version.
EXPECTED_FINGERPRINT = "af34562382dda885bc51235ba4f0d74dfb256b0063fd4bfee434ccb6646b609f"


@pytest.fixture(scope="module")
def data() -> DemoData:
    return generate()


def rows(data: DemoData, table: str) -> list[dict]:
    return [dict(zip(COLUMNS[table], row, strict=True)) for row in data.tables[table]]


def test_same_seed_gives_the_pinned_dataset(data: DemoData) -> None:
    assert data.fingerprint() == EXPECTED_FINGERPRINT
    assert generate(seed=1).fingerprint() != EXPECTED_FINGERPRINT


def test_order_totals_match_their_items(data: DemoData) -> None:
    totals: dict[int, Decimal] = defaultdict(Decimal)
    for item in rows(data, "order_items"):
        totals[item["order_id"]] += item["line_total"]
    for order in rows(data, "orders"):
        assert order["total_amount"] == totals[order["order_id"]] + order["shipping_fee"]


def test_customers_never_order_before_signing_up(data: DemoData) -> None:
    signed_up = {c["customer_id"]: c["signed_up_at"] for c in rows(data, "customers")}
    for order in rows(data, "orders"):
        assert signed_up[order["customer_id"]] <= order["ordered_at"]


def test_payments_agree_with_order_status(data: DemoData) -> None:
    attempts: dict[int, list[str]] = defaultdict(list)
    for payment in rows(data, "payments"):
        attempts[payment["order_id"]].append(payment["status"])
    for order in rows(data, "orders"):
        final = attempts[order["order_id"]][-1]
        if order["status"] == "cancelled":
            assert final in ("failed", "refunded")
        elif order["status"] == "returned":
            assert final == "refunded"
        else:
            assert final == "captured"


def test_data_has_patterns_worth_asking_about(data: DemoData) -> None:
    orders = rows(data, "orders")
    assert set(Counter(o["status"] for o in orders)) == {
        "processing",
        "shipped",
        "delivered",
        "cancelled",
        "returned",
    }
    per_month = Counter((o["ordered_at"].year, o["ordered_at"].month) for o in orders)
    assert len(per_month) == 24
    assert per_month[2026, 12] > 1.5 * per_month[2026, 2]
    assert sum(v for (y, _), v in per_month.items() if y == 2026) > 1.2 * sum(
        v for (y, _), v in per_month.items() if y == 2025
    )
