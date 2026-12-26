"""SQL read back in plain words. A wrong wording here would mislead users, so it is exact."""

import pytest

from app.evaluation.benchmark import CASES
from app.evaluation.sql_samples import NORMAL
from app.sqlguard.reading import read_sql, safety_checks
from app.sqlguard.validator import validate
from tests.unit.schemas import SHOP


def read(sql: str) -> dict[str, str]:
    return {part.kind: part.words for part in read_sql(validate(sql, SHOP, 1000).sql, sql)}


def test_a_typical_query() -> None:
    assert read(
        "SELECT r.name, sum(o.total_amount) AS revenue FROM shop.orders o "
        "JOIN shop.customers c USING (customer_id) JOIN shop.regions r USING (region_id) "
        "WHERE o.status NOT IN ('cancelled', 'returned') AND o.ordered_at >= '2026-01-01' "
        "GROUP BY 1 ORDER BY revenue DESC LIMIT 5"
    ) == {
        "select": "Show region name and revenue",
        "from": "from orders, customers and regions",
        "where": "where status is not “cancelled” or “returned” and ordered at is from 2026-01-01",
        "group": "with one row per region name",
        "order": "sorted by revenue, highest first",
        "limit": "only the first 5",
    }


@pytest.mark.parametrize(
    ("condition", "words"),
    [
        ("quantity > 5", "quantity is over 5"),
        ("quantity <= 1000", "quantity is at most 1,000"),
        ("status <> 'x'", "status is not “x”"),
        ("shipped_at IS NULL", "shipped at is empty"),
        ("shipped_at IS NOT NULL", "shipped at is not empty"),
        ("ordered_at < '2026-01-01'", "ordered at is before 2026-01-01"),
        ("status LIKE 'can%'", "status starts with “can”"),
        ("status ILIKE '%can%'", "status contains “can”"),
        ("status NOT LIKE '%can%'", "some conditions match"),
        ("NOT status LIKE '%can%'", "some conditions match"),
        ("status IS NOT DISTINCT FROM 'x'", "some conditions match"),
        ("NOT (quantity > 5)", "some conditions match"),
        ("quantity > 5 OR quantity < 2", "either quantity is over 5 or quantity is under 2"),
        ("status LIKE 'a%b'", "some conditions match"),
        ("order_id BETWEEN 1 AND 9", "order id is between 1 and 9"),
        ("length(status) > 3", "some conditions match"),
    ],
)
def test_conditions(condition: str, words: str) -> None:
    sql = (
        f"SELECT order_id FROM shop.orders JOIN shop.order_items USING (order_id) WHERE {condition}"
    )
    assert read(sql)["where"] == f"where {words}"


def test_counting_a_column_is_not_counting_rows() -> None:
    sql = "SELECT count(*), count(shipped_at), count(DISTINCT customer_id) FROM shop.orders"
    assert read(sql)["select"] == (
        "Show number of rows, count of shipped at and number of different customer id"
    )


def test_our_own_row_limit_is_named_as_ours() -> None:
    assert read("SELECT name FROM shop.regions")["limit"] == "at most 1,000 rows, a limit we added"


def test_every_sample_splits_into_exactly_the_sql_that_ran() -> None:
    samples = [sql for _, sql in NORMAL] + [sql for case in CASES for sql in case.sql]
    unsplit = 0
    for sql in samples:
        final = validate(sql, SHOP, 1000).sql
        parts = read_sql(final, sql)
        unsplit += not parts
        if parts:
            assert validate("\n".join(p.sql for p in parts), SHOP, 10_000).sql == final
    # Only a UNION is too unusual to split.
    assert unsplit == 1


@pytest.mark.parametrize("sql", ["", "not sql", "DROP TABLE x", "SELECT 1; SELECT 2"])
def test_odd_sql_gives_no_words(sql: str) -> None:
    assert read_sql(sql, None) == []


def test_safety_checks_name_what_was_used() -> None:
    sql = "SELECT date_trunc('month', max(ordered_at)), round(avg(total_amount), 2) FROM shop.orders JOIN shop.customers USING (customer_id)"
    query = validate(sql, SHOP, 1000)
    checks = {c.name: c.detail for c in safety_checks(query.sql, sql, list(query.tables))}
    assert checks["Known tables"] == "shop.customers, shop.orders"
    assert checks["Allowed functions"] == "avg, date_trunc, max, round"
    assert checks["Small enough"] == "1 join"
    assert checks["Row limit"] == "We added one: 1,000 rows"
