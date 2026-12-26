"""The demo shop's tables as a schema document, without needing a database."""

from app.devtools.demo_data import COLUMNS
from app.schema.document import Column, ForeignKey, SchemaDocument, Table

_KEYS = {
    "customers": [("region_id", "regions")],
    "products": [("category_id", "categories")],
    "orders": [("customer_id", "customers")],
    "order_items": [("order_id", "orders"), ("product_id", "products")],
    "payments": [("order_id", "orders")],
}

SHOP = SchemaDocument(
    tables=[
        Table(
            schema_name="shop",
            name=name,
            columns=[Column(name=column, type="text") for column in columns],
            primary_key=[columns[0]],
            foreign_keys=[
                ForeignKey(columns=[c], references=f"shop.{t}", referenced_columns=[c])
                for c, t in _KEYS.get(name, [])
            ],
        )
        for name, columns in COLUMNS.items()
    ]
)
