"""Re-encrypt every saved database password with the first key in CREDENTIAL_KEYS."""

import asyncio
import sys

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.connections.crypto import CredentialVault, DecryptionError
from app.core.config import get_settings
from app.db.session import create_databases
from app.models import DatabaseConnection


async def rotate(
    sessions: async_sessionmaker[AsyncSession], vault: CredentialVault
) -> tuple[int, int]:
    """Return how many passwords were re-encrypted, and how many could not be read."""
    done = unreadable = 0
    async with sessions.begin() as session:
        rows = await session.scalars(
            select(DatabaseConnection)
            .where(DatabaseConnection.encrypted_password.is_not(None))
            .with_for_update()
        )
        for row in rows:
            try:
                row.encrypted_password = vault.encrypt(row, vault.decrypt(row))
                done += 1
            except DecryptionError:
                unreadable += 1
    return done, unreadable


async def _main() -> None:
    settings = get_settings()
    databases = create_databases(settings)
    try:
        done, unreadable = await rotate(databases.sessions, CredentialVault.from_settings(settings))
    finally:
        await databases.close()
    print(f"Re-encrypted {done} passwords.")
    if unreadable:
        sys.exit(f"{unreadable} could not be read. Keep the old key until you know why.")


if __name__ == "__main__":
    asyncio.run(_main())
