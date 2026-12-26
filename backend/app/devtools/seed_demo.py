"""Load the demo dataset. Replaces whatever demo data is there."""

import asyncpg

from app.core.config import DEMO_OWNER_ROLE, AdminSettings
from app.devtools.demo_data import COLUMNS, DDL, generate


async def _connect(settings: AdminSettings) -> asyncpg.Connection:
    return await asyncpg.connect(
        host=settings.db_host,
        port=settings.db_port,
        user=DEMO_OWNER_ROLE,
        password=settings.demo_owner_db_password.get_secret_value(),
        database=settings.demo_db_name,
        ssl=settings.db_tls,
        timeout=10,
    )


async def has_demo(settings: AdminSettings) -> bool:
    conn = await _connect(settings)
    try:
        return await conn.fetchval("SELECT to_regclass('shop.orders')") is not None
    finally:
        await conn.close()


async def seed_demo(settings: AdminSettings) -> dict[str, int]:
    data = generate()
    conn = await _connect(settings)
    try:
        # One transaction: readers see the old data or the new data, never half of it.
        async with conn.transaction():
            await conn.execute(DDL)
            for table, rows in data.tables.items():
                await conn.copy_records_to_table(
                    table, schema_name="shop", columns=COLUMNS[table], records=rows
                )
        await conn.execute("ANALYZE " + ", ".join(f"shop.{table}" for table in data.tables))
    finally:
        await conn.close()
    return {table: len(rows) for table, rows in data.tables.items()}
