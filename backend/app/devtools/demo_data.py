"""Generate the demo shop: two years of made-up e-commerce data.

The same seed always gives the same rows, so benchmark answers never drift. Every random
choice goes through `Random.random()`, whose output Python guarantees across versions.
"""

import hashlib
import random
from bisect import bisect
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from itertools import accumulate
from typing import Any, TypeVar

from app.connections.demo import REFERENCE_DATE

SEED = 20250101
START = date(2025, 1, 1)
CUSTOMER_COUNT = 2_000
ORDER_COUNT = 12_000

T = TypeVar("T")
Row = tuple[Any, ...]

# name, share of customers
REGIONS = [
    ("North America", 34),
    ("Europe", 27),
    ("Asia Pacific", 22),
    ("Latin America", 10),
    ("Middle East and Africa", 7),
]

# category -> (parent, demand, cost as share of price, products as (name, base price))
CATEGORIES: dict[str, tuple[str, int, float, list[tuple[str, int]]]] = {
    "Laptops": (
        "Electronics",
        7,
        0.78,
        [
            ("Ultrabook 13", 1099),
            ("Workbook 15", 1349),
            ("Studio Laptop 16", 1899),
            ("Everyday Laptop 14", 649),
            ("Student Laptop 11", 379),
        ],
    ),
    "Audio": (
        "Electronics",
        15,
        0.55,
        [
            ("Wireless Earbuds", 89),
            ("Noise Cancelling Headphones", 249),
            ("Portable Speaker", 59),
            ("Soundbar", 199),
            ("USB Microphone", 119),
        ],
    ),
    "Accessories": (
        "Electronics",
        20,
        0.42,
        [
            ("USB-C Hub", 45),
            ("Mechanical Keyboard", 95),
            ("Wireless Mouse", 35),
            ("Laptop Stand", 39),
            ("Fast Charger 65W", 29),
        ],
    ),
    "Furniture": (
        "Home",
        6,
        0.62,
        [
            ("Standing Desk", 429),
            ("Ergonomic Chair", 319),
            ("Bookshelf", 149),
            ("Side Table", 79),
            ("Monitor Shelf", 49),
        ],
    ),
    "Kitchen": (
        "Home",
        14,
        0.52,
        [
            ("Espresso Machine", 279),
            ("Chef Knife", 69),
            ("Cast Iron Pan", 45),
            ("Electric Kettle", 39),
            ("Storage Jar Set", 25),
        ],
    ),
    "Lighting": (
        "Home",
        9,
        0.48,
        [
            ("Desk Lamp", 49),
            ("Floor Lamp", 99),
            ("Smart Bulb Pack", 42),
            ("LED Strip", 22),
            ("Reading Light", 18),
        ],
    ),
    "Fitness": (
        "Sports",
        11,
        0.50,
        [
            ("Yoga Mat", 32),
            ("Adjustable Dumbbells", 229),
            ("Resistance Band Set", 24),
            ("Foam Roller", 27),
            ("Jump Rope", 14),
        ],
    ),
    "Outdoor": (
        "Sports",
        8,
        0.56,
        [
            ("Two Person Tent", 179),
            ("Hiking Backpack", 129),
            ("Sleeping Bag", 89),
            ("Insulated Bottle", 29),
            ("Trekking Poles", 55),
        ],
    ),
}
VARIANTS = [("Classic", 1.0), ("Plus", 1.25), ("Lite", 0.8)]

FIRST_NAMES = (
    "Aarav Aisha Alex Amara Ana Ben Carlos Chen Chloe Daniel Diego Elena Emma Fatima Grace "
    "Hana Ivan Jack Kavya Leo Lina Lucas Maya Mei Noah Olivia Omar Priya Rohan Sara Sofia "
    "Tariq Tom Uma Victor Wei Yara Yusuf Zara Zoe"
).split()
LAST_NAMES = (
    "Adams Ali Brown Chen Costa Das Evans Fischer Garcia Gupta Haddad Ito Jones Kaya Khan "
    "Kim Kowalski Lopez Martin Mensah Moreau Nair Nguyen Novak Okafor Patel Rossi Santos "
    "Sato Shah Silva Singh Smith Tanaka Torres Wang Weber Wilson Yilmaz Zhang"
).split()

SEGMENTS = [("Consumer", 70), ("Small Business", 22), ("Enterprise", 8)]
PAYMENT_METHODS = [("card", 58), ("paypal", 22), ("bank_transfer", 12), ("gift_card", 8)]
# January to December. November and December are the holiday peak.
MONTH_DEMAND = [0.80, 0.78, 0.90, 0.92, 0.98, 1.00, 0.95, 0.97, 1.02, 1.08, 1.55, 1.65]
YEARLY_GROWTH = 0.35

DDL = """
DROP TABLE IF EXISTS shop.payments, shop.order_items, shop.orders, shop.products,
    shop.categories, shop.customers, shop.regions;

CREATE TABLE shop.regions (
    region_id integer PRIMARY KEY,
    name text NOT NULL UNIQUE
);
CREATE TABLE shop.customers (
    customer_id integer PRIMARY KEY,
    region_id integer NOT NULL REFERENCES shop.regions,
    full_name text NOT NULL,
    email text NOT NULL UNIQUE,
    segment text NOT NULL CHECK (segment IN ('Consumer', 'Small Business', 'Enterprise')),
    signed_up_at timestamptz NOT NULL
);
CREATE TABLE shop.categories (
    category_id integer PRIMARY KEY,
    name text NOT NULL UNIQUE,
    department text NOT NULL
);
CREATE TABLE shop.products (
    product_id integer PRIMARY KEY,
    category_id integer NOT NULL REFERENCES shop.categories,
    name text NOT NULL UNIQUE,
    unit_price numeric(10, 2) NOT NULL CHECK (unit_price > 0),
    unit_cost numeric(10, 2) NOT NULL CHECK (unit_cost > 0),
    is_active boolean NOT NULL
);
CREATE TABLE shop.orders (
    order_id integer PRIMARY KEY,
    customer_id integer NOT NULL REFERENCES shop.customers,
    status text NOT NULL
        CHECK (status IN ('processing', 'shipped', 'delivered', 'cancelled', 'returned')),
    ordered_at timestamptz NOT NULL,
    shipped_at timestamptz,
    delivered_at timestamptz,
    shipping_fee numeric(10, 2) NOT NULL CHECK (shipping_fee >= 0),
    total_amount numeric(12, 2) NOT NULL CHECK (total_amount >= 0)
);
CREATE TABLE shop.order_items (
    order_item_id integer PRIMARY KEY,
    order_id integer NOT NULL REFERENCES shop.orders,
    product_id integer NOT NULL REFERENCES shop.products,
    quantity integer NOT NULL CHECK (quantity > 0),
    unit_price numeric(10, 2) NOT NULL,
    discount_percent integer NOT NULL CHECK (discount_percent BETWEEN 0 AND 100),
    line_total numeric(12, 2) NOT NULL,
    UNIQUE (order_id, product_id)
);
CREATE TABLE shop.payments (
    payment_id integer PRIMARY KEY,
    order_id integer NOT NULL REFERENCES shop.orders,
    method text NOT NULL,
    status text NOT NULL CHECK (status IN ('captured', 'failed', 'refunded')),
    amount numeric(12, 2) NOT NULL,
    paid_at timestamptz NOT NULL
);

CREATE INDEX ON shop.customers (region_id);
CREATE INDEX ON shop.products (category_id);
CREATE INDEX ON shop.orders (customer_id);
CREATE INDEX ON shop.orders (ordered_at);
CREATE INDEX ON shop.order_items (product_id);
CREATE INDEX ON shop.payments (order_id);

COMMENT ON TABLE shop.regions IS 'Sales regions. Every customer belongs to one.';
COMMENT ON TABLE shop.customers IS 'People and companies that have an account.';
COMMENT ON TABLE shop.categories IS 'Product categories, grouped into departments.';
COMMENT ON TABLE shop.products IS 'Products for sale, including discontinued ones.';
COMMENT ON TABLE shop.orders IS
    'One row per order. Revenue normally leaves out cancelled and returned orders.';
COMMENT ON TABLE shop.order_items IS 'Products inside each order. One row per product.';
COMMENT ON TABLE shop.payments IS
    'Payment attempts. An order can have a failed attempt followed by a captured one.';
COMMENT ON COLUMN shop.products.unit_price IS 'Current list price in USD.';
COMMENT ON COLUMN shop.products.unit_cost IS 'What one unit costs us, in USD.';
COMMENT ON COLUMN shop.products.is_active IS 'False when the product is discontinued.';
COMMENT ON COLUMN shop.orders.total_amount IS 'Sum of line totals plus shipping, in USD.';
COMMENT ON COLUMN shop.order_items.unit_price IS 'Price per unit at the time of the order.';
COMMENT ON COLUMN shop.order_items.line_total IS 'quantity * unit_price after the discount.';
"""

COLUMNS: dict[str, list[str]] = {
    "regions": ["region_id", "name"],
    "customers": ["customer_id", "region_id", "full_name", "email", "segment", "signed_up_at"],
    "categories": ["category_id", "name", "department"],
    "products": ["product_id", "category_id", "name", "unit_price", "unit_cost", "is_active"],
    "orders": [
        "order_id",
        "customer_id",
        "status",
        "ordered_at",
        "shipped_at",
        "delivered_at",
        "shipping_fee",
        "total_amount",
    ],
    "order_items": [
        "order_item_id",
        "order_id",
        "product_id",
        "quantity",
        "unit_price",
        "discount_percent",
        "line_total",
    ],
    "payments": ["payment_id", "order_id", "method", "status", "amount", "paid_at"],
}


@dataclass
class DemoData:
    tables: dict[str, list[Row]] = field(default_factory=lambda: {name: [] for name in COLUMNS})

    def fingerprint(self) -> str:
        """Identifies the exact dataset an evaluation was run on."""
        digest = hashlib.sha256()
        for name, rows in self.tables.items():
            digest.update(name.encode())
            for row in rows:
                digest.update("|".join(str(value) for value in row).encode())
                digest.update(b"\n")
        return digest.hexdigest()


class _Picker:
    """Weighted choice that uses only `Random.random()`."""

    def __init__(self, rng: random.Random, weights: Sequence[float]) -> None:
        self._rng = rng
        self._totals = list(accumulate(weights))

    def index(self) -> int:
        return bisect(self._totals, self._rng.random() * self._totals[-1])


def _pick(rng: random.Random, options: Sequence[T]) -> T:
    return options[int(rng.random() * len(options))]


def _pick_weighted(rng: random.Random, options: Sequence[tuple[T, int]]) -> T:
    return options[_Picker(rng, [weight for _, weight in options]).index()][0]


def _money(value: Decimal | float) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), ROUND_HALF_UP)


def _moment(rng: random.Random, day: date) -> datetime:
    second = int(rng.random() * 86_400)
    return datetime(day.year, day.month, day.day, tzinfo=UTC) + timedelta(seconds=second)


def _add_products(rng: random.Random, tables: dict[str, list[Row]]) -> list[float]:
    """Fill categories and products. Returns how much demand each product gets."""
    demand: list[float] = []
    for category_id, (category, spec) in enumerate(CATEGORIES.items(), start=1):
        department, category_demand, cost_share, products = spec
        tables["categories"].append((category_id, category, department))
        for name, base_price in products:
            for variant, factor in VARIANTS:
                price = _money(round(base_price * factor) - 0.01)
                cost = _money(float(price) * (cost_share + (rng.random() - 0.5) * 0.08))
                product_id = len(tables["products"]) + 1
                is_active = rng.random() > 0.08
                tables["products"].append(
                    (product_id, category_id, f"{name} {variant}", price, cost, is_active)
                )
                demand.append(category_demand * (0.4 + rng.random() * 1.6))
    return demand


def _add_customers(rng: random.Random, tables: dict[str, list[Row]]) -> None:
    region_ids = [(index, share) for index, (_, share) in enumerate(REGIONS, start=1)]
    # A third already had an account when the data starts.
    first_signup = START - timedelta(days=365)
    span = (REFERENCE_DATE - first_signup).days
    signups = sorted(
        _moment(rng, first_signup + timedelta(days=int(rng.random() * span)))
        for _ in range(CUSTOMER_COUNT)
    )
    for customer_id, signed_up_at in enumerate(signups, start=1):
        first, last = _pick(rng, FIRST_NAMES), _pick(rng, LAST_NAMES)
        email = f"{first}.{last}.{customer_id}@example.com".lower()
        tables["customers"].append(
            (
                customer_id,
                _pick_weighted(rng, region_ids),
                f"{first} {last}",
                email,
                _pick_weighted(rng, SEGMENTS),
                signed_up_at,
            )
        )


def _order_times(rng: random.Random) -> list[datetime]:
    days = [START + timedelta(days=n) for n in range((REFERENCE_DATE - START).days + 1)]
    weights = [
        MONTH_DEMAND[day.month - 1]
        * (1 + YEARLY_GROWTH * (day - START).days / 365)
        * (1.15 if day.weekday() >= 5 else 1.0)
        for day in days
    ]
    picker = _Picker(rng, weights)
    return sorted(_moment(rng, days[picker.index()]) for _ in range(ORDER_COUNT))


def _order_progress(
    rng: random.Random, ordered_at: datetime
) -> tuple[str, datetime | None, datetime | None]:
    """Status and dates that agree with each other and with the reference date."""
    now = datetime(2026, 12, 31, 23, 59, 59, tzinfo=UTC)
    if rng.random() < 0.06:
        return "cancelled", None, None
    shipped_at = ordered_at + timedelta(hours=6 + rng.random() * 60)
    delivered_at = shipped_at + timedelta(hours=30 + rng.random() * 140)
    if shipped_at > now:
        return "processing", None, None
    if delivered_at > now:
        return "shipped", shipped_at, None
    status = "returned" if rng.random() < 0.05 else "delivered"
    return status, shipped_at, delivered_at


def _add_orders(rng: random.Random, tables: dict[str, list[Row]], demand: list[float]) -> None:
    products = tables["products"]
    signups = [row[5] for row in tables["customers"]]
    segments = [row[4] for row in tables["customers"]]
    product_picker = _Picker(rng, demand)
    # Squaring makes a small group of loyal customers place many of the orders.
    loyalty = [(0.15 + rng.random()) ** 2 for _ in signups]
    loyalty_totals = list(accumulate(loyalty))

    for order_id, ordered_at in enumerate(_order_times(rng), start=1):
        # Customers are sorted by signup, so this limits the draw to existing accounts.
        known = bisect(signups, ordered_at)
        customer = bisect(loyalty_totals, rng.random() * loyalty_totals[known - 1])
        business = segments[customer] != "Consumer"

        wanted = 1 + _Picker(rng, [40, 27, 18, 10, 5]).index()
        chosen = dict.fromkeys(product_picker.index() for _ in range(wanted))
        subtotal = Decimal(0)
        for product_index in chosen:
            product_id, _, _, price, _, _ = products[product_index]
            quantity = 1 + _Picker(rng, [20, 25, 25, 20, 10] if business else [78, 16, 6]).index()
            discount = _pick_weighted(rng, [(0, 70), (5, 10), (10, 12), (20, 8)])
            line_total = _money(price * quantity * (100 - discount) / 100)
            subtotal += line_total
            tables["order_items"].append(
                (
                    len(tables["order_items"]) + 1,
                    order_id,
                    product_id,
                    quantity,
                    price,
                    discount,
                    line_total,
                )
            )

        shipping = Decimal("0.00") if subtotal >= 100 else Decimal("7.99")
        total = subtotal + shipping
        status, shipped_at, delivered_at = _order_progress(rng, ordered_at)
        tables["orders"].append(
            (order_id, customer + 1, status, ordered_at, shipped_at, delivered_at, shipping, total)
        )
        _add_payments(rng, tables, order_id, status, ordered_at, total)


def _add_payments(
    rng: random.Random,
    tables: dict[str, list[Row]],
    order_id: int,
    status: str,
    ordered_at: datetime,
    total: Decimal,
) -> None:
    method = _pick_weighted(rng, PAYMENT_METHODS)
    paid_at = ordered_at + timedelta(seconds=20 + int(rng.random() * 100))
    if status == "cancelled":
        attempts = ["failed"] if rng.random() < 0.5 else ["refunded"]
    elif status == "returned":
        attempts = ["refunded"]
    else:
        attempts = ["failed", "captured"] if rng.random() < 0.04 else ["captured"]
    for number, attempt in enumerate(attempts):
        tables["payments"].append(
            (
                len(tables["payments"]) + 1,
                order_id,
                method,
                attempt,
                total,
                paid_at + timedelta(minutes=3 * number),
            )
        )


def generate(seed: int = SEED) -> DemoData:
    rng = random.Random(seed)  # noqa: S311 - repeatable data, not security
    data = DemoData()
    data.tables["regions"] = [(i, name) for i, (name, _) in enumerate(REGIONS, start=1)]
    demand = _add_products(rng, data.tables)
    _add_customers(rng, data.tables)
    _add_orders(rng, data.tables, demand)
    return data
