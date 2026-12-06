"""Brings the database schema up to date at startup, with Alembic.

A new database gets every migration. A database created before migrations existed (the
app used to build its tables with ``create_all``) may be older than the baseline: tables
and columns added since then are missing. It is first brought up to the baseline (missing
tables created, missing columns added with their defaults so existing rows stay valid),
then stamped at the baseline revision and upgraded from there.
"""

import logging
from decimal import Decimal
from pathlib import Path

import sqlalchemy as sa
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import inspect
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine

from alembic import command
from app.db.base import Base

logger = logging.getLogger(__name__)

BACKEND = Path(__file__).resolve().parents[2]
BASELINE = "0001"


def alembic_config(connection: Connection | None = None) -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    if connection is not None:
        config.attributes["connection"] = connection
    return config


def head_revision() -> str:
    head = ScriptDirectory.from_config(alembic_config()).get_current_head()
    assert head is not None, "no migrations found"
    return head


def _server_default(column: sa.Column) -> sa.TextClause | sa.sql.elements.ClauseElement | None:
    """A database-side default from the model's Python default, when it is a constant."""
    default = column.default
    if default is None or not default.is_scalar:
        return None
    value = default.arg
    if isinstance(value, bool):
        return sa.true() if value else sa.false()
    if isinstance(value, int | float | Decimal):
        return sa.text(str(value) if not isinstance(value, Decimal) else f"'{value}'")
    if isinstance(value, str):
        return sa.text("'" + value.replace("'", "''") + "'")
    if hasattr(value, "value"):  # a StrEnum member
        return sa.text("'" + str(value.value).replace("'", "''") + "'")
    return None


def _flatten(diffs: list) -> list[tuple]:
    flat: list[tuple] = []
    for diff in diffs:
        if isinstance(diff, list):
            flat.extend(_flatten(diff))
        else:
            flat.append(diff)
    return flat


def _bring_to_baseline(connection: Connection) -> None:
    """Adds what an old ``create_all`` database lacks; never drops or rewrites anything."""
    Base.metadata.create_all(connection)  # missing tables only; existing ones are left
    context = MigrationContext.configure(connection)
    operations = Operations(context)
    for diff in _flatten(compare_metadata(context, Base.metadata)):
        if diff[0] != "add_column":
            if diff[0] not in ("remove_index", "remove_table", "remove_column"):
                logger.info("old database differs from the models: %s", diff[0])
            continue
        _schema, table, column = diff[1], diff[2], diff[3]
        added = column._copy()
        if not added.nullable and added.server_default is None:
            server_default = _server_default(column)
            if server_default is not None:
                added.server_default = sa.schema.DefaultClause(server_default)
            else:
                # No constant to fill old rows with: allow empty values instead of failing.
                added.nullable = True
        logger.info("adding missing column %s.%s", table, added.name)
        operations.add_column(table, added)


def _upgrade(connection: Connection) -> str:
    config = alembic_config(connection)
    tables = set(inspect(connection).get_table_names())
    if "alembic_version" not in tables and "users" in tables:
        logger.info("database predates migrations; bringing it to the baseline")
        _bring_to_baseline(connection)
        command.stamp(config, BASELINE)
        result = "adopted"
    else:
        result = "upgraded"
    command.upgrade(config, "head")
    return result


async def migrate(engine: AsyncEngine) -> str:
    """Upgrades the schema to the newest revision; returns "upgraded" or "adopted"."""
    import app.models  # noqa: F401  (registers every table on the metadata)

    async with engine.begin() as connection:
        return await connection.run_sync(_upgrade)
