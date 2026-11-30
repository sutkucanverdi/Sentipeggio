"""Shared fixtures. Everything runs on an in-memory database with fake credentials."""

import base64
import os
from collections.abc import AsyncIterator

# Must be set before any app module reads settings. Values are throwaway test fixtures.
os.environ.update(
    {
        "MASTER_ENCRYPTION_KEY": base64.b64encode(b"t" * 32).decode(),
        "JWT_SECRET": "test-only-jwt-secret-not-used-anywhere-else",
        "DATABASE_URL": "sqlite+aiosqlite:///:memory:",
        "EXECUTION_MODE": "mock",
        "GEMINI_API_KEY": "",
        "ALLOW_UNVERIFIED_PERMISSIONS_ON_SANDBOX": "false",
        "EXCHANGE_FEE_RATE": "0.00075",
        "CONFIRMATION_MODE": "price_required",
        "DEFILLAMA_API_KEY": "",
        "TELEGRAM_BOT_TOKEN": "",
        # Tests never reach the internet; outlook tests inject their own transports.
        "PUBLIC_MARKET_DATA": "false",
        "NEWS_FEEDS": "",
        # Scenario tests explicitly grant permission; empty lists are tested separately.
        "OPERATOR_EMAILS": "trader@example.com,a@example.com",
    }
)

import pytest  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.db.session import build_engine, create_schema  # noqa: E402


@pytest.fixture
async def engine() -> AsyncIterator[AsyncEngine]:
    db_engine = build_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    await create_schema(db_engine)
    yield db_engine
    await db_engine.dispose()


@pytest.fixture
def session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


@pytest.fixture
async def session(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    async with session_factory() as db_session:
        yield db_session
