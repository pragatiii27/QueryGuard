"""Create, find and save queries. Every query is limited to one workspace."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import audit
from app.api.dependencies import Access
from app.connections.service import get_connection
from app.core.errors import AppError
from app.models import Query, QueryResult, SavedQuery
from app.queries.runner import MAX_THREAD


async def get_query(session: AsyncSession, access: Access, query_id: uuid.UUID) -> Query:
    query = await session.scalar(
        select(Query).where(Query.id == query_id, Query.workspace_id == access.workspace.id)
    )
    if query is None:
        raise AppError("query_not_found", "Query not found.", 404)
    return query


async def get_result(session: AsyncSession, query: Query) -> QueryResult | None:
    result: QueryResult | None = await session.scalar(
        select(QueryResult).where(
            QueryResult.query_id == query.id,
            QueryResult.workspace_id == query.workspace_id,
            QueryResult.expires_at > datetime.now(UTC),
        )
    )
    return result


async def list_queries(
    session: AsyncSession,
    access: Access,
    *,
    search: str | None,
    status: str | None,
    connection_id: uuid.UUID | None,
    limit: int,
    offset: int,
) -> tuple[list[Query], int]:
    where = [Query.workspace_id == access.workspace.id]
    if search:
        where.append(
            or_(
                Query.question.icontains(search, autoescape=True),
                Query.generated_sql.icontains(search, autoescape=True),
            )
        )
    if status:
        where.append(Query.status == status)
    if connection_id:
        where.append(Query.connection_id == connection_id)
    total = await session.scalar(select(func.count(Query.id)).where(*where))
    rows = await session.scalars(
        select(Query)
        .where(*where)
        .order_by(Query.created_at.desc(), Query.id)
        .limit(limit)
        .offset(offset)
    )
    return list(rows), total or 0


async def ask(
    session: AsyncSession, access: Access, *, question: str, connection_id: uuid.UUID
) -> Query:
    await get_connection(session, access, connection_id)
    return await _add(
        session,
        Query(
            workspace_id=access.workspace.id,
            user_id=access.user.id,
            connection_id=connection_id,
            question=question,
            origin="ask",
        ),
    )


async def reply(session: AsyncSession, access: Access, *, query_id: uuid.UUID, text: str) -> Query:
    """Answer a clarification question. The new query keeps the first question."""
    parent = await get_query(session, access, query_id)
    if parent.status != "needs_clarification" or parent.connection_id is None:
        raise AppError("not_waiting", "This question is not waiting for a reply.", 409)
    depth, current = 1, parent
    while current.reply and current.parent_query_id:
        current = await get_query(session, access, current.parent_query_id)
        depth += 1
    if depth >= MAX_THREAD:
        raise AppError("too_many_replies", "Please ask a new, more exact question.", 409)
    return await _add(
        session,
        Query(
            workspace_id=access.workspace.id,
            user_id=access.user.id,
            connection_id=parent.connection_id,
            parent_query_id=parent.id,
            question=parent.question,
            reply=text,
            origin="reply",
        ),
    )


async def follow_up(
    session: AsyncSession, access: Access, *, query_id: uuid.UUID, text: str
) -> Query:
    """Ask something that builds on an earlier answer."""
    parent = await get_query(session, access, query_id)
    if parent.status != "succeeded":
        raise AppError("cannot_follow_up", "Follow-ups need a question with an answer.", 409)
    if parent.connection_id is None:
        raise AppError("connection_deleted", "The database connection was deleted.", 409)
    return await _add(
        session,
        Query(
            workspace_id=access.workspace.id,
            user_id=access.user.id,
            connection_id=parent.connection_id,
            parent_query_id=parent.id,
            question=text,
            origin="follow_up",
        ),
    )


async def earlier_questions(session: AsyncSession, query: Query) -> list[Query]:
    """The questions this one builds on, oldest first."""
    found: list[Query] = []
    current = query
    while current.origin in ("reply", "follow_up") and current.parent_query_id:
        parent = await session.scalar(
            select(Query).where(
                Query.id == current.parent_query_id, Query.workspace_id == query.workspace_id
            )
        )
        if parent is None or len(found) == MAX_THREAD:
            break
        # A clarification is part of the same question, not one of its own.
        if current.origin == "follow_up":
            found.append(parent)
        current = parent
    return found[::-1]


async def rerun(session: AsyncSession, access: Access, query_id: uuid.UUID) -> tuple[Query, str]:
    """Run the same SQL on today's data. Returns the new query and the SQL to check again."""
    original = await get_query(session, access, query_id)
    if not original.generated_sql or original.validation_status != "passed":
        raise AppError("nothing_to_run", "This question has no SQL that can run again.", 409)
    if original.connection_id is None:
        raise AppError("connection_deleted", "The database connection was deleted.", 409)
    query = Query(
        workspace_id=access.workspace.id,
        user_id=access.user.id,
        connection_id=original.connection_id,
        parent_query_id=original.id,
        question=original.question,
        sql_explanation=original.sql_explanation,
        assumptions=original.assumptions,
        origin="rerun",
    )
    return await _add(session, query), original.generated_sql


async def _add(session: AsyncSession, query: Query) -> Query:
    query.id = uuid.uuid4()
    query.created_at = datetime.now(UTC)
    session.add(query)
    await session.commit()
    await session.refresh(query)
    return query


# --- Saved queries ---------------------------------------------------------


async def get_saved(session: AsyncSession, access: Access, saved_id: uuid.UUID) -> SavedQuery:
    saved = await session.scalar(
        select(SavedQuery).where(
            SavedQuery.id == saved_id, SavedQuery.workspace_id == access.workspace.id
        )
    )
    if saved is None:
        raise AppError("saved_query_not_found", "Saved query not found.", 404)
    return saved


async def list_saved(
    session: AsyncSession, access: Access, limit: int, offset: int
) -> tuple[list[SavedQuery], int]:
    mine = SavedQuery.workspace_id == access.workspace.id
    total = await session.scalar(select(func.count(SavedQuery.id)).where(mine))
    rows = await session.scalars(
        select(SavedQuery)
        .where(mine)
        .order_by(SavedQuery.created_at.desc(), SavedQuery.id)
        .limit(limit)
        .offset(offset)
    )
    return list(rows), total or 0


async def save(
    session: AsyncSession, access: Access, query_id: uuid.UUID, name: str | None
) -> SavedQuery:
    """Only a query that already passed can be saved. There is no way to send in raw SQL."""
    query = await get_query(session, access, query_id)
    if query.status != "succeeded" or not query.generated_sql or query.connection_id is None:
        raise AppError("cannot_save", "Only a query that worked can be saved.", 409)
    saved = SavedQuery(
        workspace_id=access.workspace.id,
        connection_id=query.connection_id,
        created_by=access.user.id,
        name=name or query.question[:200],
        question=query.question,
        sql=query.generated_sql,
    )
    session.add(saved)
    await session.flush()
    _audit(session, access, "saved_query.create", saved.id)
    await session.commit()
    return saved


async def rename_saved(
    session: AsyncSession, access: Access, saved_id: uuid.UUID, name: str
) -> SavedQuery:
    saved = await get_saved(session, access, saved_id)
    saved.name = name
    _audit(session, access, "saved_query.rename", saved.id)
    await session.commit()
    await session.refresh(saved)
    return saved


async def delete_saved(session: AsyncSession, access: Access, saved_id: uuid.UUID) -> None:
    await session.delete(await get_saved(session, access, saved_id))
    _audit(session, access, "saved_query.delete", saved_id)
    await session.commit()


async def run_saved(
    session: AsyncSession, access: Access, saved_id: uuid.UUID
) -> tuple[Query, str]:
    saved = await get_saved(session, access, saved_id)
    query = Query(
        workspace_id=access.workspace.id,
        user_id=access.user.id,
        connection_id=saved.connection_id,
        question=saved.question,
        origin="saved",
    )
    return await _add(session, query), saved.sql


def _audit(session: AsyncSession, access: Access, action: str, saved_id: uuid.UUID) -> None:
    audit.record(
        session,
        action,
        user_id=access.user.id,
        workspace_id=access.workspace.id,
        resource=("saved_query", saved_id),
    )
