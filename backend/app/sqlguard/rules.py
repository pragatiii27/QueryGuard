"""What the validator allows. Anything that is not listed here is refused.

An allowlist fails safe: a feature we forgot about is blocked, not let through.
"""

from sqlglot import exp

# Parts of a query that only read data.
SAFE_NODES = frozenset(
    "Alias All Any Between Column CTE DataType DataTypeParam Distinct Div DPipe EQ Escape "
    "Filter From GT GTE Group Having Identifier In Interval IntDiv Is Join JSONPath JSONPathKey "
    "JSONPathRoot JSONPathSubscript Like ILike Limit Literal Boolean LT LTE Mod Mul Neg NEQ "
    "Not Null NullSafeEQ NullSafeNEQ Offset Order Ordered Paren Add Select Star Sub Subquery "
    "Table TableAlias Tuple Union Except Intersect Values Var Where Window WindowSpec With "
    "WithinGroup Rollup Cube GroupingSets".split()
)

# Functions that compute a value from their arguments and touch nothing else.
# Left out on purpose: anything that sleeps, reads files, reads settings, or can turn a
# short text into a huge one (repeat, lpad, replace, format, string_agg, array_agg).
SAFE_FUNCTIONS = frozenset(
    "Abs And Avg Case Cast Ceil Coalesce Concat ConcatWs Corr Count CumeDist CurrentDate "
    "CurrentTimestamp DateFromParts DatePart DateTrunc DenseRank Exists Exp Extract FirstValue "
    "Floor Greatest If Initcap JSONExtract JSONExtractScalar Lag LastValue Lead Least Left "
    "Length Ln Log LogicalAnd LogicalOr Lower Max Min NthValue Ntile Nullif Or PercentileCont "
    "PercentileDisc PercentRank Pow Rank Right Round RowNumber Sign SplitPart Sqrt Stddev "
    "StddevPop StddevSamp StrPosition Substring Sum TimestampTrunc TimeToStr Trim Trunc Upper "
    "Variance VariancePop WidthBucket Mode".split()
)
SAFE_UNKNOWN_FUNCTIONS = frozenset(
    "age date_part justify_days justify_interval regr_slope regr_intercept regr_r2 trunc "
    "isfinite char_length date_bin".split()
)

# Casting to types such as regclass can look up names in the system catalog.
SAFE_TYPES = frozenset(
    {
        exp.DType.BIGINT, exp.DType.BOOLEAN, exp.DType.CHAR, exp.DType.DATE, exp.DType.DECIMAL,
        exp.DType.DOUBLE, exp.DType.FLOAT, exp.DType.INT, exp.DType.INTERVAL,
        exp.DType.SMALLINT, exp.DType.TEXT, exp.DType.TIME, exp.DType.TIMESTAMP,
        exp.DType.TIMESTAMPTZ, exp.DType.UUID, exp.DType.VARCHAR,
    }
)  # fmt: skip

# Options that these nodes may carry. SELECT INTO and FOR UPDATE are options, not nodes.
_QUERY_TAIL = {"with_", "order", "limit", "offset"}
SAFE_OPTIONS: dict[type[exp.Expr], set[str]] = {
    exp.Select: _QUERY_TAIL
    | {"expressions", "distinct", "from_", "joins", "where", "group", "having", "windows"},
    exp.SetOperation: _QUERY_TAIL | {"this", "expression", "distinct"},
    exp.Table: {"this", "alias", "db", "joins"},
    exp.Join: {"this", "on", "side", "kind", "using"},
    exp.Subquery: {"this", "alias", "joins"},
    exp.With: {"expressions"},
    exp.CTE: {"this", "alias"},
}

WRITE_NAMES = {
    "Insert": "INSERT", "Update": "UPDATE", "Delete": "DELETE", "Merge": "MERGE",
    "Drop": "DROP", "Alter": "ALTER", "Create": "CREATE", "TruncateTable": "TRUNCATE",
    "Copy": "COPY", "Grant": "GRANT", "Revoke": "REVOKE", "Set": "SET", "Into": "SELECT INTO",
    "Lock": "FOR UPDATE", "Transaction": "BEGIN", "Commit": "COMMIT", "Rollback": "ROLLBACK",
}  # fmt: skip
