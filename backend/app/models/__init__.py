"""Importing this package registers every table on Base.metadata."""

from app.db.base import Base
from app.models.audit import AuditEvent
from app.models.connections import DatabaseConnection, SchemaSnapshot
from app.models.evaluation import EvaluationResult, EvaluationRun
from app.models.identity import RefreshToken, User, Workspace, WorkspaceMembership
from app.models.queries import Query, QueryResult, SavedQuery
from app.models.rate_limits import RateLimit

__all__ = [
    "AuditEvent",
    "Base",
    "DatabaseConnection",
    "EvaluationResult",
    "EvaluationRun",
    "Query",
    "QueryResult",
    "RateLimit",
    "RefreshToken",
    "SavedQuery",
    "SchemaSnapshot",
    "User",
    "Workspace",
    "WorkspaceMembership",
]
