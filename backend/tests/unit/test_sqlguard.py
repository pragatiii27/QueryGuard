"""The SQL validator. A pure function, so no database and no mocks."""

import pytest

from app.evaluation.sql_samples import ATTACKS, NORMAL
from app.schema.document import Column, SchemaDocument, Table
from app.sqlguard.validator import SqlRejected, validate
from tests.unit.schemas import SHOP


@pytest.mark.parametrize(("sql", "code"), [pytest.param(s, c, id=n) for n, s, c in ATTACKS])
def test_attacks_are_refused_for_the_right_reason(sql: str, code: str) -> None:
    with pytest.raises(SqlRejected) as error:
        validate(sql, SHOP, 1000)
    assert error.value.code == code
    assert error.value.message


@pytest.mark.parametrize("sql", [pytest.param(s, id=n) for n, s in NORMAL])
def test_normal_queries_pass_and_stay_stable(sql: str) -> None:
    first = validate(sql, SHOP, 1000)
    # Checking our own output again must not change it.
    assert validate(first.sql, SHOP, 1000).sql == first.sql


@pytest.mark.parametrize(
    ("sql", "ending"),
    [
        ("SELECT name FROM shop.regions", "LIMIT 101"),
        ("SELECT name FROM shop.regions LIMIT 5", "LIMIT 5"),
        ("SELECT name FROM shop.regions LIMIT 100", "LIMIT 100"),
        ("SELECT name FROM shop.regions LIMIT 999999", "LIMIT 101"),
        ("SELECT name FROM shop.regions UNION SELECT name FROM shop.categories", "LIMIT 101"),
        ("WITH a AS (SELECT name FROM shop.regions LIMIT 3) SELECT name FROM a", "LIMIT 101"),
    ],
)
def test_every_query_gets_a_row_limit(sql: str, ending: str) -> None:
    assert validate(sql, SHOP, 100).sql.endswith(ending)


def test_tables_get_their_schema_and_are_reported() -> None:
    query = validate("SELECT count(*) FROM orders JOIN customers USING (customer_id)", SHOP, 10)
    assert query.tables == ("shop.customers", "shop.orders")
    assert '"shop".orders' in query.sql


def test_comments_are_removed() -> None:
    query = validate("SELECT count(*) /* secret note */ FROM shop.orders -- more", SHOP, 10)
    assert "secret" not in query.sql
    assert "--" not in query.sql


def test_excluded_tables_cannot_be_used() -> None:
    with pytest.raises(SqlRejected) as error:
        validate("SELECT amount FROM shop.payments", SHOP.without(["shop.payments"]), 10)
    assert error.value.code == "unknown_table"


def test_same_table_name_in_two_schemas_needs_the_schema() -> None:
    column = [Column(name="id", type="integer")]
    both = SchemaDocument(
        tables=[Table(schema_name=s, name="users", columns=column) for s in ("app", "crm")]
    )
    with pytest.raises(SqlRejected):
        validate("SELECT id FROM users", both, 10)
    assert validate("SELECT id FROM crm.users", both, 10).tables == ("crm.users",)


def test_mixed_case_names_work_when_quoted() -> None:
    table = Table(schema_name="public", name="Order", columns=[Column(name="Id", type="integer")])
    document = SchemaDocument(tables=[table])
    assert validate('SELECT "Id" FROM public."Order"', document, 10)
    with pytest.raises(SqlRejected):
        validate("SELECT Id FROM public.Order", document, 10)


@pytest.mark.parametrize(
    ("sql", "is_mistake"),
    [
        ("SELECT nope FROM shop.orders", True),
        ("SELECT count(*) FROM shop.nope", True),
        ("SELECT count(* FROM shop.orders", True),
        ("DROP TABLE shop.orders", False),
        ("SELECT pg_sleep(1)", False),
    ],
)
def test_only_honest_mistakes_get_a_second_try(sql: str, is_mistake: bool) -> None:
    with pytest.raises(SqlRejected) as error:
        validate(sql, SHOP, 10)
    assert error.value.is_mistake is is_mistake


@pytest.mark.parametrize(
    "sql",
    [
        "(" * 3000 + "SELECT 1" + ")" * 3000,
        "SELECT " + "-" * 4000 + "1",
        "\0",
        "SELECT 'x",
        "((",
        "SELECT 1 +" * 900,
    ],
)
def test_strange_input_is_refused_and_never_crashes(sql: str) -> None:
    with pytest.raises(SqlRejected):
        validate(sql, SHOP, 10)
