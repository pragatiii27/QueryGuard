"""Create workspaces."""

from sqlalchemy.ext.asyncio import AsyncSession

from app import audit
from app.connections.demo import demo_connection
from app.core.config import Settings
from app.models import User, Workspace, WorkspaceMembership


async def create_workspace(
    session: AsyncSession, settings: Settings, owner: User, name: str
) -> Workspace:
    """Add a workspace with its owner and the demo database. The caller commits."""
    workspace = Workspace(name=name)
    session.add(workspace)
    await session.flush()
    demo = demo_connection(settings)
    demo.workspace_id = workspace.id
    session.add_all(
        [WorkspaceMembership(workspace_id=workspace.id, user_id=owner.id, role="owner"), demo]
    )
    audit.record(
        session,
        "workspace.create",
        user_id=owner.id,
        workspace_id=workspace.id,
        resource=("workspace", workspace.id),
    )
    return workspace
