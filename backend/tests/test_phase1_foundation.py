import base64
import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import ExecutionMode, Settings
from app.core.constants import TESTNET_CHAIN_IDS
from app.core.crypto import SecretCipher, SecretDecryptionError
from app.db.base import Base
from app.db.session import build_engine, check_connection, create_schema
from app.intelligence.documents import ingest_document, search_chunks
from app.intelligence.embeddings import HashingEmbedder
from app.models import (
    DocumentChunk,
    RiskProfile,
    SignalEvent,
    Token,
    TradeOrder,
    User,
    UserExchangeKey,
)
from app.models.enums import (
    DocumentSourceType,
    Exchange,
    OrderRole,
    OrderSide,
    OrderType,
    SignalDirection,
    SignalEventType,
    VenueType,
)

KEY_A = base64.b64encode(b"a" * 32).decode()
KEY_B = base64.b64encode(b"b" * 32).decode()


def _user(email: str = "ops@example.test") -> User:
    return User(email=email, password_hash="x")


def _exchange_key(user_id: str, **overrides) -> UserExchangeKey:
    values = {
        "user_id": user_id,
        "exchange": Exchange.BYBIT,
        "api_key_enc": "enc",
        "api_secret_enc": "enc",
        "key_fingerprint": "f" * 16,
        "key_preview": "abcd…wxyz",
    }
    return UserExchangeKey(**(values | overrides))


class TestModels:
    def test_every_required_table_is_registered(self):
        assert {
            "tokens",
            "document_chunks",
            "signal_events",
            "user_exchange_keys",
            "dex_wallet_configs",
            "trade_orders",
            "positions",
            "risk_profiles",
        } <= set(Base.metadata.tables)

    async def test_database_connection(self, engine):
        assert await check_connection(engine) is True

    async def test_foreign_keys_are_enforced(self, session):
        session.add(_exchange_key("missing-user"))
        with pytest.raises(IntegrityError):
            await session.commit()

    async def test_money_roundtrip_is_exact(self, session):
        token = Token(symbol="ARB", name="Arbitrum", price_usd=Decimal("0.123456789012345678"))
        session.add(token)
        await session.commit()
        session.expire_all()
        stored = (await session.execute(select(Token))).scalar_one()
        assert stored.price_usd == Decimal("0.123456789012345678")

    async def test_datetimes_come_back_timezone_aware(self, session):
        user = _user()
        session.add(user)
        await session.commit()
        session.expire_all()
        stored = (await session.execute(select(User))).scalar_one()
        assert stored.created_at.tzinfo is not None
        assert datetime.now(UTC) - stored.created_at < timedelta(minutes=1)

    async def test_embedding_dimension_is_validated(self, session):
        session.add(
            DocumentChunk(
                source_type=DocumentSourceType.AUDIT,
                source_uri="mem://a",
                document_hash="h",
                chunk_index=0,
                embedding_model="m",
                content="x",
                embedding=[0.1, 0.2],
            )
        )
        with pytest.raises(Exception, match="768 dimensions"):
            await session.commit()

    async def test_signal_dedupe_key_is_unique(self, session):
        token = Token(symbol="ARB", name="Arbitrum")
        session.add(token)
        await session.flush()
        for _ in range(2):
            session.add(
                SignalEvent(
                    dedupe_key="unlock:ARB:1",
                    token_id=token.id,
                    event_type=SignalEventType.TOKEN_UNLOCK,
                    direction=SignalDirection.SHORT,
                    source="test",
                    title="dup",
                )
            )
        with pytest.raises(IntegrityError):
            await session.commit()

    async def test_client_order_id_prevents_double_submission(self, session):
        user = _user()
        session.add(user)
        await session.flush()
        for _ in range(2):
            session.add(
                TradeOrder(
                    client_order_id="cp-1",
                    user_id=user.id,
                    venue_type=VenueType.CEX,
                    venue="bybit",
                    execution_mode="mock",
                    symbol="ARB/USDT:USDT",
                    side=OrderSide.BUY,
                    role=OrderRole.ENTRY,
                    order_type=OrderType.MARKET,
                    amount=Decimal(1),
                )
            )
        with pytest.raises(IntegrityError):
            await session.commit()


class TestDatabaseHardLimits:
    async def test_withdraw_enabled_key_cannot_be_stored(self, session):
        user = _user()
        session.add(user)
        await session.flush()
        session.add(_exchange_key(user.id, can_withdraw=True))
        with pytest.raises(IntegrityError):
            await session.commit()

    @pytest.mark.parametrize(
        "overrides",
        [
            {"max_capital_per_trade": Decimal("0.051")},
            {"max_leverage": 6},
            {"dex_max_pool_share": Decimal("0.05")},
        ],
    )
    async def test_risk_ceilings_are_enforced_in_the_database(self, session, overrides):
        user = _user()
        session.add(user)
        await session.flush()
        session.add(RiskProfile(user_id=user.id, **overrides))
        with pytest.raises(IntegrityError):
            await session.commit()

    async def test_risk_profile_defaults_match_the_rulebook(self, session):
        user = _user()
        session.add(user)
        await session.flush()
        profile = RiskProfile(user_id=user.id)
        session.add(profile)
        await session.commit()
        assert profile.max_capital_per_trade == Decimal("0.02")
        assert profile.max_leverage == 3
        assert profile.stop_loss_pct == Decimal("0.03")
        assert (profile.tp1_pct, profile.tp2_pct) == (Decimal("0.05"), Decimal("0.10"))
        assert profile.auto_trade_enabled is False


class TestCipher:
    def test_roundtrip_and_randomized_ciphertext(self):
        cipher = SecretCipher(KEY_A)
        first, second = cipher.encrypt("s3cret", "ctx"), cipher.encrypt("s3cret", "ctx")
        assert first != second and "s3cret" not in first
        assert cipher.decrypt(first, "ctx") == "s3cret"

    def test_ciphertext_is_bound_to_its_owner(self):
        cipher = SecretCipher(KEY_A)
        token = cipher.encrypt("s3cret", "user:1")
        with pytest.raises(SecretDecryptionError):
            cipher.decrypt(token, "user:2")

    def test_tampering_is_detected(self):
        cipher = SecretCipher(KEY_A)
        token = cipher.encrypt("s3cret", "ctx")
        flipped = token[:-2] + ("AA" if token[-2:] != "AA" else "BB")
        with pytest.raises(SecretDecryptionError):
            cipher.decrypt(flipped, "ctx")

    def test_wrong_key_cannot_decrypt(self):
        token = SecretCipher(KEY_A).encrypt("s3cret", "ctx")
        with pytest.raises(SecretDecryptionError):
            SecretCipher(KEY_B).decrypt(token, "ctx")

    def test_key_rotation_keeps_old_ciphertext_readable(self):
        old_token = SecretCipher(KEY_A).encrypt("s3cret", "ctx")
        rotated = SecretCipher(KEY_B, (KEY_A,))
        assert rotated.decrypt(old_token, "ctx") == "s3cret"
        assert rotated.needs_rotation(old_token) is True
        assert rotated.needs_rotation(rotated.encrypt("x", "ctx")) is False

    @pytest.mark.parametrize("bad", ["not base64!!", base64.b64encode(b"short").decode()])
    def test_weak_or_malformed_master_key_is_refused(self, bad):
        with pytest.raises(ValueError):
            SecretCipher(bad)


class TestSafetyConfig:
    _base = {"master_encryption_key": KEY_A, "jwt_secret": "x" * 40}

    @pytest.mark.parametrize("mode", ["live", "mainnet", "LIVE", "production"])
    def test_live_execution_cannot_be_configured(self, mode):
        with pytest.raises(ValidationError):
            Settings(execution_mode=mode, **self._base)

    def test_real_venues_are_the_default(self, monkeypatch):
        # Real data by default; the test suite opts into mock through conftest.
        monkeypatch.delenv("EXECUTION_MODE", raising=False)
        monkeypatch.delenv("LIVE_TRADING_ENABLED", raising=False)
        settings = Settings(_env_file=None, **self._base)
        assert settings.execution_mode is ExecutionMode.TESTNET
        assert settings.live_trading_enabled is False

    def test_relative_sqlite_path_does_not_depend_on_the_working_directory(self):
        settings = Settings(
            _env_file=None, database_url="sqlite+aiosqlite:///./x.db", **self._base
        )
        assert settings.database_url.endswith("/backend/x.db")
        assert "/./" not in settings.database_url

    def test_short_jwt_secret_is_refused(self):
        with pytest.raises(ValidationError):
            Settings(master_encryption_key=KEY_A, jwt_secret="short")

    def test_mainnet_chain_ids_are_not_allowed(self):
        assert not {1, 10, 56, 137, 8453, 42161} & set(TESTNET_CHAIN_IDS)


@pytest.mark.postgres
@pytest.mark.skipif(not os.getenv("TEST_POSTGRES_URL"), reason="TEST_POSTGRES_URL not set")
async def test_postgres_pgvector_cosine_search():
    engine = build_engine(os.environ["TEST_POSTGRES_URL"])
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.drop_all)
        await create_schema(engine)
        async with engine.connect() as connection:
            extension = await connection.execute(
                text("SELECT extname FROM pg_extension WHERE extname = 'vector'")
            )
            assert extension.scalar_one() == "vector"
            index = await connection.execute(
                text("SELECT indexdef FROM pg_indexes WHERE indexname = :n"),
                {"n": "ix_document_chunks_embedding_hnsw"},
            )
            assert "hnsw" in index.scalar_one()

        embedder = HashingEmbedder(768)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            token = Token(symbol="ARB", name="Arbitrum", price_usd=Decimal("0.123456789012345678"))
            session.add(token)
            await session.flush()
            for uri, body in (
                ("noise", "Community forum moderation guidelines and etiquette."),
                ("match", "Team allocation unlock vesting cliff schedule."),
            ):
                await ingest_document(
                    session, embedder, body, DocumentSourceType.GITBOOK, uri, uri, token.id
                )
            hits = await search_chunks(session, embedder, "team unlock vesting", token.id, 1)
            assert hits[0].source_uri == "match"
            assert hits[0].score > 0

            token_id = token.id
            session.expire_all()
            stored = await session.get(Token, token_id)
            assert stored.price_usd == Decimal("0.123456789012345678")

            user = _user()
            session.add(user)
            await session.flush()
            session.add(RiskProfile(user_id=user.id, max_capital_per_trade=Decimal("0.03")))
            with pytest.raises(IntegrityError):
                await session.commit()
    finally:
        await engine.dispose()
