"""Alembic environment.

The app runs migrations itself at startup (``app.db.migrations``) and passes its own
connection in ``config.attributes["connection"]``. Run by hand (``alembic upgrade head``,
``alembic revision --autogenerate -m "..."``), it connects to DATABASE_URL from the
settings. ``render_as_batch`` lets column changes work on SQLite, which cannot ALTER most
things in place.
"""

import asyncio

from alembic import context
from sqlalchemy.engine import Connection
from sqlalchemy.pool import NullPool

import app.models  # noqa: F401  (registers every table on the metadata)
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import build_engine

target_metadata = Base.metadata


def _run(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        render_as_batch=True,
        # The project's column types (Money, UTCDateTime, EmbeddingVector) live here.
        user_module_prefix="app.db.types.",
    )
    with context.begin_transaction():
        context.run_migrations()


async def _main() -> None:
    engine = build_engine(get_settings().database_url, poolclass=NullPool)
    async with engine.connect() as connection:
        await connection.run_sync(_run)
        await connection.commit()
    await engine.dispose()


_given = context.config.attributes.get("connection")
if _given is not None:
    _run(_given)
else:
    asyncio.run(_main())
