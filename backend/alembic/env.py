import asyncio
from typing import Any

from alembic import context
from sqlalchemy import Connection
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401  registers every table
from app.core.config import get_settings
from app.db.base import Base

OPTIONS: dict[str, Any] = {"target_metadata": Base.metadata, "compare_type": True, "compare_server_default": True}


def run(connection: Connection) -> None:
    context.configure(connection=connection, **OPTIONS)
    with context.begin_transaction():
        # One migration at a time, when several containers start together.
        connection.exec_driver_sql("SELECT pg_advisory_xact_lock(4711200)")
        context.run_migrations()


async def online() -> None:
    engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
    async with engine.connect() as connection:
        await connection.run_sync(run)
        await connection.commit()
    await engine.dispose()


if context.is_offline_mode():
    context.configure(url=get_settings().database_url, literal_binds=True, **OPTIONS)
    with context.begin_transaction():
        context.run_migrations()
else:
    asyncio.run(online())
