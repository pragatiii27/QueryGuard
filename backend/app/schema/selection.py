"""Pick the tables that fit a question, so a large schema does not fill the prompt.

Plain word matching plus foreign keys. It is easy to explain and test. Embeddings would be
the next step if the benchmark shows that this misses tables.
"""

import re

from app.schema.document import SchemaDocument, Table

SEND_ALL_UP_TO = 15
MAX_MATCHES = 8
MAX_TABLES = 20

_STOP_WORDS = frozenset(
    "a an and are as at be by did do does for from get give had has have how i in is it list "
    "many me most much my of on or our per show than that the their there they this to top "
    "us was we were what when where which who whose will with you id".split()
)
# Everyday words for things that databases often name differently.
_SYNONYMS = {
    "client": "customer", "buyer": "customer", "shopper": "customer",
    "sale": "order", "purchase": "order", "revenue": "order", "sold": "order",
    "item": "product", "goods": "product", "paid": "payment", "refund": "payment",
    "country": "region", "area": "region", "staff": "employee", "worker": "employee",
}  # fmt: skip


def _stem(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def words(text: str) -> set[str]:
    split_camel = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    found = {_stem(word) for word in re.findall(r"[^\W_]+", split_camel.lower())}
    return found - _STOP_WORDS


def _score(table: Table, question: set[str]) -> float:
    name = words(table.name)
    columns = set().union(*(words(column.name) for column in table.columns))
    comments = words(" ".join(filter(None, [table.comment, *(c.comment for c in table.columns)])))
    return (
        5 * len(question & name)
        + 2 * len(question & (columns - name))
        + 0.5 * len(question & (comments - columns - name))
    )


def _links(document: SchemaDocument) -> dict[str, set[str]]:
    links: dict[str, set[str]] = {name: set() for name in document.names()}
    for table in document.tables:
        for key in table.foreign_keys:
            if key.references in links:
                links[table.full_name].add(key.references)
                links[key.references].add(table.full_name)
    return links


def select_tables(document: SchemaDocument, question: str) -> SchemaDocument:
    """Return a smaller schema: the best matches and the tables they are linked to."""
    if len(document.tables) <= SEND_ALL_UP_TO:
        return document
    terms = words(question)
    terms |= {_SYNONYMS[term] for term in terms if term in _SYNONYMS}
    scored = [(score, table) for table in document.tables if (score := _score(table, terms))]
    scored.sort(key=lambda pair: (-pair[0], pair[1].full_name))
    chosen = [table.full_name for _, table in scored[:MAX_MATCHES]]

    links = _links(document)
    # A table that connects two matches is needed for the join, so it goes first.
    neighbours = {name for match in chosen for name in links[match]} - set(chosen)
    ranked = sorted(neighbours, key=lambda name: (-len(links[name] & set(chosen)), name))
    keep = set(chosen + ranked[: MAX_TABLES - len(chosen)])
    return SchemaDocument(tables=[t for t in document.tables if t.full_name in keep])
