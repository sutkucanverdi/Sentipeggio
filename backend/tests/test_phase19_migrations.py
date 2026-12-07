"""Migrations: they build exactly the models' schema, and older databases are adopted."""

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import async_sessionmaker

import app.models  # noqa: F401
from app.db.base import Base
from app.db.migrations import BASELINE, head_revision, migrate
from app.db.session import build_engine, create_schema
from app.models import RiskProfile, User


@pytest.fixture
async def file_engine(tmp_path):
    engine = build_engine(f"sqlite+aiosqlite:///{tmp_path / 'sentipeggio.db'}")
    yield engine
    await engine.dispose()


def _differences(connection):
    context = MigrationContext.configure(
        connection, opts={"compare_type": True, "render_as_batch": True}
    )
    return compare_metadata(context, Base.metadata)


def _version(connection):
    return MigrationContext.configure(connection).get_current_revision()


async def test_a_new_database_gets_exactly_the_models_schema(file_engine):
    assert await migrate(file_engine) == "upgraded"
    async with file_engine.connect() as connection:
        assert await connection.run_sync(_differences) == []
        assert await connection.run_sync(_version) == head_revision()


async def test_a_database_made_by_create_all_is_adopted_without_losing_rows(file_engine):
    await create_schema(file_engine)
    async with file_engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO users (id, email, password_hash, is_active, created_at, updated_at) "
                "VALUES ('u1', 'kept@example.com', 'x', 1, '2026-01-01', '2026-01-01')"
            )
        )
    assert await migrate(file_engine) == "adopted"
    async with file_engine.connect() as connection:
        assert await connection.run_sync(_version) == head_revision()
        email = (await connection.execute(text("SELECT email FROM users"))).scalar_one()
    assert email == "kept@example.com"


async def test_running_twice_changes_nothing(file_engine):
    await migrate(file_engine)
    assert await migrate(file_engine) == "upgraded"
    async with file_engine.connect() as connection:
        tables = await connection.run_sync(lambda sync: set(inspect(sync).get_table_names()))
    assert "alembic_version" in tables and "news_outcomes" in tables


async def test_an_older_database_gets_its_missing_tables_and_columns(file_engine):
    # As a database from an earlier version: no news tables, no newer profile columns.
    await create_schema(file_engine)
    async with async_sessionmaker(file_engine)() as session:
        session.add(User(id="u1", email="old@example.com", password_hash="x"))
        await session.flush()
        session.add(RiskProfile(user_id="u1"))
        await session.commit()
    async with file_engine.begin() as connection:
        await connection.execute(text("DROP TABLE news_outcomes"))
        await connection.execute(text("DROP TABLE bot_decisions"))
        await connection.execute(text("DROP TABLE news_articles"))
        await connection.execute(text("ALTER TABLE risk_profiles DROP COLUMN news_trading_enabled"))
        await connection.execute(text("ALTER TABLE risk_profiles DROP COLUMN min_news_impact"))
    assert await migrate(file_engine) == "adopted"
    async with file_engine.connect() as connection:
        missing = [
            diff
            for diff in await connection.run_sync(_differences)
            if not isinstance(diff, list) and diff[0] in ("add_table", "add_column")
        ]
        row = (
            await connection.execute(
                text("SELECT news_trading_enabled, min_news_impact FROM risk_profiles")
            )
        ).one()
        tables = await connection.run_sync(lambda sync: set(inspect(sync).get_table_names()))
    assert missing == []
    assert {"news_articles", "bot_decisions", "news_outcomes"} <= tables
    # The old row got the models' defaults for the new columns.
    assert (bool(row[0]), row[1]) == (False, 70)


def test_the_baseline_is_the_first_revision():
    assert BASELINE == "0001"
    assert head_revision()
