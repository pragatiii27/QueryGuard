"""What we know about a customer's database. Stored as one JSON document."""

from pydantic import BaseModel


class Column(BaseModel):
    name: str
    type: str
    nullable: bool = True
    comment: str | None = None


class ForeignKey(BaseModel):
    columns: list[str]
    references: str
    referenced_columns: list[str]


class Table(BaseModel):
    schema_name: str
    name: str
    kind: str = "table"
    comment: str | None = None
    columns: list[Column]
    primary_key: list[str] = []
    foreign_keys: list[ForeignKey] = []
    # Rules such as "status is one of ...". They tell the model which values exist.
    checks: list[str] = []

    @property
    def full_name(self) -> str:
        return f"{self.schema_name}.{self.name}"


class SchemaDocument(BaseModel):
    tables: list[Table]

    def without(self, excluded: list[str]) -> "SchemaDocument":
        """Leave out tables that the workspace does not want used."""
        hidden = set(excluded)
        return SchemaDocument(tables=[t for t in self.tables if t.full_name not in hidden])

    def names(self) -> set[str]:
        return {table.full_name for table in self.tables}
