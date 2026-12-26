from app.queries.generation import describe_schema
from app.schema.document import Column, SchemaDocument, Table
from app.schema.selection import MAX_TABLES, select_tables, words
from tests.unit.schemas import SHOP


def big_schema() -> SchemaDocument:
    noise = [
        Table(
            schema_name="misc",
            name=f"archive_{n}",
            columns=[Column(name="id", type="integer"), Column(name="payload", type="text")],
        )
        for n in range(200)
    ]
    return SchemaDocument(tables=[*noise, *SHOP.tables])


def test_a_small_schema_is_sent_whole() -> None:
    assert select_tables(SHOP, "anything") == SHOP


def test_finds_tables_by_name_and_column() -> None:
    chosen = select_tables(big_schema(), "How many customers signed up last month?").names()
    assert "shop.customers" in chosen
    assert len(chosen) <= MAX_TABLES


def test_adds_the_tables_needed_for_a_join() -> None:
    chosen = select_tables(big_schema(), "Which regions have the most payments?").names()
    # Neither word names these two, but the join runs through them.
    assert {"shop.regions", "shop.customers", "shop.orders", "shop.payments"} <= chosen


def test_knows_common_business_words() -> None:
    assert "shop.orders" in select_tables(big_schema(), "total revenue").names()


def test_no_match_gives_an_empty_schema() -> None:
    assert select_tables(big_schema(), "weather tomorrow").tables == []


def test_words_are_compared_without_plural_or_style() -> None:
    assert words("OrderItems") == words("order_item")
    assert words("Which categories?") == {"category"}


def test_description_shows_keys() -> None:
    text = describe_schema(SHOP)
    assert "order_id text primary key" in text
    assert "customer_id text references shop.customers.customer_id" in text
