"""End-to-end platform tests through the HTTP API, against mock venues only."""

import hashlib
import hmac
import json
from datetime import timedelta
from decimal import Decimal as D

import httpx
import pytest
from sqlalchemy import select

from app.api.deps import SlidingWindowLimiter, failed_logins, login_limiter
from app.api.routes import signal_updates, summarize_pnl
from app.core.config import get_settings
from app.core.crypto import get_cipher
from app.core.security import (
    create_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.db.base import utcnow
from app.db.session import get_session
from app.dex.executor import connect_testnet
from app.dex.mock_rpc import MockEvmProvider
from app.dex.wallet import address_of, seal_private_key
from app.intelligence.market_data import MockMarketData
from app.main import app
from app.models import (
    AuditLog,
    DexWalletConfig,
    NotificationChannel,
    Position,
    RiskProfile,
    SignalEvent,
    Token,
    TradeOrder,
    UserExchangeKey,
)
from app.models.enums import (
    Exchange,
    NotificationKind,
    PositionStatus,
    SignalDirection,
    SignalEventType,
    SignalStatus,
    VenueType,
)
from app.services import runtime
from app.services.jobs import run_tick
from app.services.notifications import (
    Notifier,
    UnsafeUrlError,
    channel_context,
    seal_channel_target,
    sign_payload,
    validate_public_url,
)
from app.services.orchestrator import ExecutionOrchestrator, seal_credentials
from app.trading.cex_executor import ExchangeCredentials
from app.trading.mock_exchange import get_mock_exchange, reset_mock_exchanges
from app.trading.risk import RiskViolation

PASSWORD = "correct-horse-battery"
ROUTER = "0x" + "d4" * 20
FAKE_WALLET_KEY = "0x" + "11" * 32
API_KEY = "fake-trade-only-key"


@pytest.fixture(autouse=True)
def clean_runtime():
    reset_mock_exchanges()
    runtime.get_market_data.cache_clear()
    login_limiter.reset()
    failed_logins.reset()
    app.state.rate_limiter.reset()
    yield
    reset_mock_exchanges()


@pytest.fixture
async def client(session_factory):
    async def override():
        async with session_factory() as db_session:
            yield db_session

    app.dependency_overrides[get_session] = override
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http
    app.dependency_overrides.clear()


@pytest.fixture
async def tokens(session):
    arb = Token(
        symbol="ARB",
        name="Arbitrum",
        price_usd=D(1),
        market_cap_usd=D(2_000_000_000),
        cex_symbol="ARB/USDT:USDT",
    )
    uni = Token(symbol="UNI", name="Uniswap", price_usd=D(8), cex_symbol="UNI/USDT:USDT")
    session.add_all([arb, uni])
    await session.commit()
    return arb, uni


async def signup(http, email="trader@example.com") -> dict:
    response = await http.post(
        "/api/v1/auth/register", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def add_key(http, headers, exchange="bybit", api_key=API_KEY):
    return await http.post(
        "/api/v1/exchange-keys",
        headers=headers,
        json={"exchange": exchange, "api_key": api_key, "api_secret": "fake-secret"},
    )


RISK = {
    "auto_trade_enabled": True,
    "max_capital_per_trade": "0.02",
    "max_leverage": 3,
    "stop_loss_pct": "0.03",
    "tp1_pct": "0.05",
    "tp2_pct": "0.10",
    "tp1_fraction": "0.5",
    "trailing_stop_pct": None,
    "max_slippage_bps": 50,
    "daily_loss_limit_pct": "0.05",
    "max_open_positions": 5,
    "min_signal_score": 40,
    "dex_max_pool_share": "0.03",
}


async def trader(http, email="trader@example.com", **risk) -> dict:
    headers = await signup(http, email)
    assert (await add_key(http, headers)).status_code == 201
    response = await http.put("/api/v1/risk/profile", headers=headers, json=RISK | risk)
    assert response.status_code == 200, response.text
    return headers


async def confirmed_signal(http, headers, scenario="unlock", symbol="ARB") -> dict:
    created = await http.post(
        "/api/v1/demo/signals", headers=headers, json={"scenario": scenario, "symbol": symbol}
    )
    assert created.status_code == 201, created.text
    moved = await http.post(
        f"/api/v1/demo/signals/{created.json()['id']}/market-move", headers=headers, json={}
    )
    assert moved.status_code == 200, moved.text
    return moved.json()


async def set_price(http, headers, symbol, price):
    response = await http.post(
        "/api/v1/demo/price", headers=headers, json={"symbol": symbol, "price": str(price)}
    )
    assert response.status_code == 200, response.text


async def positions(http, headers) -> list[dict]:
    return (await http.get("/api/v1/trades/positions", headers=headers)).json()


class TestAuth:
    def test_password_hash_roundtrip(self):
        stored = hash_password(PASSWORD)
        assert PASSWORD not in stored
        assert verify_password(PASSWORD, stored) and not verify_password("wrong", stored)

    def test_malformed_hash_is_not_an_error(self):
        assert verify_password("x", "garbage") is False

    def test_token_roundtrip_and_tamper(self):
        token = create_token("user-1")
        assert decode_token(token) == ("user-1", 0)
        assert decode_token(token[:-3] + "abc") is None

    async def test_register_login_me(self, client):
        headers = await signup(client)
        assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 200
        login = await client.post(
            "/api/v1/auth/login", json={"email": "TRADER@example.com", "password": PASSWORD}
        )
        assert login.status_code == 200

    async def test_duplicate_email(self, client):
        await signup(client)
        repeat = await client.post(
            "/api/v1/auth/register", json={"email": "trader@example.com", "password": PASSWORD}
        )
        assert repeat.status_code == 409

    async def test_wrong_password_and_unknown_user_look_the_same(self, client):
        await signup(client)
        wrong = await client.post(
            "/api/v1/auth/login", json={"email": "trader@example.com", "password": "x" * 12}
        )
        unknown = await client.post(
            "/api/v1/auth/login", json={"email": "ghost@example.com", "password": "x" * 12}
        )
        assert wrong.status_code == unknown.status_code == 401
        assert wrong.json() == unknown.json()

    async def test_weak_password_is_refused(self, client):
        response = await client.post(
            "/api/v1/auth/register", json={"email": "a@example.com", "password": "short"}
        )
        assert response.status_code == 422

    @pytest.mark.parametrize(
        "path",
        ["/api/v1/signals", "/api/v1/exchange-keys", "/api/v1/risk/profile", "/api/v1/trades/pnl"],
    )
    async def test_endpoints_require_auth(self, client, path):
        assert (await client.get(path)).status_code == 401

    async def test_login_is_rate_limited(self, client):
        body = {"email": "a@example.com", "password": "x" * 12}
        codes = [
            (await client.post("/api/v1/auth/login", json=body)).status_code for _ in range(11)
        ]
        assert codes[-1] == 429

    async def test_quick_page_refreshes_are_not_limited(self, client):
        # About ten refreshes of a busy page in a minute, from one machine.
        codes = {(await client.get("/api/v1/system")).status_code for _ in range(400)}
        assert codes == {200}

    async def test_api_limit_answers_429(self, client):
        app.state.rate_limiter.limit = 3
        try:
            codes = [(await client.get("/api/v1/system")).status_code for _ in range(4)]
        finally:
            app.state.rate_limiter.limit = get_settings().rate_limit_per_minute
        assert codes == [200, 200, 200, 429]

    def test_sliding_window(self):
        limiter = SlidingWindowLimiter(2, 10)
        assert limiter.allow("a", 0) and limiter.allow("a", 1)
        assert not limiter.allow("a", 2)
        assert limiter.allow("a", 11)
        assert limiter.allow("b", 2)

    async def test_security_headers(self, client):
        response = await client.get("/health")
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-frame-options"] == "DENY"

    async def test_system_reports_no_live_trading(self, client):
        body = (await client.get("/api/v1/system")).json()
        assert body["execution_mode"] == "mock" and body["live_trading_available"] is False


class TestExchangeKeys:
    async def test_key_is_encrypted_and_never_returned(self, client, session):
        headers = await signup(client)
        response = await add_key(client, headers)
        assert response.status_code == 201
        assert API_KEY not in response.text and "fake-secret" not in response.text

        stored = (await session.execute(select(UserExchangeKey))).scalar_one()
        assert API_KEY not in stored.api_key_enc
        assert "fake-secret" not in stored.api_secret_enc
        assert stored.can_withdraw is False

    @pytest.mark.parametrize("exchange", ["binance", "bybit", "okx"])
    async def test_withdraw_key_is_rejected_and_not_stored(self, client, session, exchange):
        headers = await signup(client)
        response = await add_key(client, headers, exchange, "my-withdraw-key")
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "withdraw_enabled"
        assert (await session.execute(select(UserExchangeKey))).first() is None

    async def test_rejection_is_audited(self, client, session):
        await add_key(client, await signup(client), "bybit", "my-withdraw-key")
        actions = (await session.execute(select(AuditLog.action))).scalars().all()
        assert "exchange_key_rejected" in actions

    async def test_gate_is_refused_as_unverifiable(self, client):
        response = await add_key(client, await signup(client), "gate")
        assert response.json()["detail"]["code"] == "permissions_unverifiable"

    async def test_invalid_key_is_refused(self, client):
        response = await add_key(client, await signup(client), "okx", "invalid-key")
        assert response.json()["detail"]["code"] == "invalid_credentials"

    async def test_duplicate_label(self, client):
        headers = await signup(client)
        await add_key(client, headers)
        assert (await add_key(client, headers)).status_code == 409

    async def test_users_cannot_touch_each_others_keys(self, client):
        owner = await signup(client, "owner@example.com")
        other = await signup(client, "other@example.com")
        key_id = (await add_key(client, owner)).json()["id"]
        assert (await client.get("/api/v1/exchange-keys", headers=other)).json() == []
        deleted = await client.delete(f"/api/v1/exchange-keys/{key_id}", headers=other)
        assert deleted.status_code == 404

    async def test_delete_own_key(self, client):
        headers = await signup(client)
        key_id = (await add_key(client, headers)).json()["id"]
        assert (
            await client.delete(f"/api/v1/exchange-keys/{key_id}", headers=headers)
        ).status_code == 204


class TestDexWallets:
    async def test_generated_wallet_exposes_only_the_address(self, client):
        headers = await signup(client)
        response = await client.post(
            "/api/v1/dex-wallets",
            headers=headers,
            json={"chain_id": 421614, "router_address": ROUTER},
        )
        assert response.status_code == 201
        assert response.json()["address"].startswith("0x")
        assert "private" not in response.text

    async def test_imported_key_is_sealed(self, client, session):
        headers = await signup(client)
        await client.post(
            "/api/v1/dex-wallets",
            headers=headers,
            json={"chain_id": 421614, "router_address": ROUTER, "private_key": FAKE_WALLET_KEY},
        )
        stored = (await session.execute(select(DexWalletConfig))).scalar_one()
        assert FAKE_WALLET_KEY[2:] not in stored.private_key_enc
        assert stored.address == address_of(FAKE_WALLET_KEY)

    @pytest.mark.parametrize("chain_id", [1, 42161, 137])
    async def test_mainnet_wallets_are_refused(self, client, chain_id):
        response = await client.post(
            "/api/v1/dex-wallets",
            headers=await signup(client),
            json={"chain_id": chain_id, "router_address": ROUTER},
        )
        assert response.status_code == 422

    async def test_invalid_private_key(self, client):
        response = await client.post(
            "/api/v1/dex-wallets",
            headers=await signup(client),
            json={"chain_id": 421614, "router_address": ROUTER, "private_key": "nope"},
        )
        assert response.status_code == 422


class TestRiskApi:
    async def test_defaults_keep_auto_trading_off(self, client):
        body = (await client.get("/api/v1/risk/profile", headers=await signup(client))).json()
        assert body["auto_trade_enabled"] is False
        assert D(body["max_capital_per_trade"]) == D("0.02")

    @pytest.mark.parametrize(
        "override",
        [
            {"max_capital_per_trade": "0.051"},
            {"max_leverage": 6},
            {"dex_max_pool_share": "0.04"},
            {"tp1_pct": "0.2", "tp2_pct": "0.1"},
        ],
    )
    async def test_limits_above_the_ceiling_are_refused(self, client, override):
        response = await client.put(
            "/api/v1/risk/profile", headers=await signup(client), json=RISK | override
        )
        assert response.status_code == 422

    async def test_simulator(self, client):
        response = await client.post(
            "/api/v1/risk/simulate",
            headers=await signup(client),
            json={"trades": 50, "paths": 100, "seed": 1},
        )
        assert response.status_code == 200
        assert set(response.json()["curves"]) == {"p05", "p50", "p95"}


class TestEndToEnd:
    async def test_unlock_flow_from_event_to_bracketed_short(self, client, tokens):
        headers = await trader(client)
        created = await client.post(
            "/api/v1/demo/signals", headers=headers, json={"scenario": "unlock"}
        )
        assert created.json()["status"] == "awaiting_confirmation"
        assert await positions(client, headers) == []

        moved = await client.post(
            f"/api/v1/demo/signals/{created.json()['id']}/market-move", headers=headers, json={}
        )
        signal = moved.json()
        assert signal["status"] == "executed"
        assert signal["direction"] == "short"

        [position] = await positions(client, headers)
        assert position["direction"] == "short"
        assert position["status"] == "open"
        assert D(position["stop_price"]) > D(position["entry_price"])

        orders = (await client.get("/api/v1/trades/orders", headers=headers)).json()
        assert sorted(o["role"] for o in orders) == [
            "entry",
            "stop_loss",
            "take_profit",
            "take_profit",
        ]
        assert all(o["execution_mode"] == "mock" for o in orders)

    async def test_dao_flow_opens_a_long(self, client, tokens):
        headers = await trader(client)
        signal = await confirmed_signal(client, headers, "dao")
        assert (signal["direction"], signal["status"]) == ("long", "executed")

    async def test_margin_stays_within_two_percent(self, client, tokens):
        headers = await trader(client)
        await confirmed_signal(client, headers)
        [position] = await positions(client, headers)
        assert D(position["margin_usd"]) <= D(10_000) * D("0.02") * D("1.01")
        assert position["leverage"] <= 3

    async def test_small_move_does_not_trade(self, client, tokens):
        headers = await trader(client)
        created = await client.post(
            "/api/v1/demo/signals", headers=headers, json={"scenario": "unlock"}
        )
        moved = await client.post(
            f"/api/v1/demo/signals/{created.json()['id']}/market-move",
            headers=headers,
            json={"move_pct": "0.019"},
        )
        assert moved.json()["status"] == "awaiting_confirmation"
        assert await positions(client, headers) == []

    async def test_adverse_move_does_not_trade(self, client, tokens):
        headers = await trader(client)
        created = await client.post(
            "/api/v1/demo/signals", headers=headers, json={"scenario": "dao"}
        )
        await client.post(
            f"/api/v1/demo/signals/{created.json()['id']}/market-move",
            headers=headers,
            json={"move_pct": "0.05", "with_signal": False},
        )
        assert await positions(client, headers) == []

    async def test_user_without_auto_trade_gets_no_position(self, client, tokens):
        headers = await trader(client, auto_trade_enabled=False)
        await confirmed_signal(client, headers)
        assert await positions(client, headers) == []

    async def test_score_below_user_threshold_is_skipped(self, client, tokens):
        headers = await trader(client, min_signal_score=100)
        signal = await confirmed_signal(client, headers)
        assert signal["status"] == "confirmed"
        assert await positions(client, headers) == []

    async def test_one_position_per_market(self, client, tokens):
        headers = await trader(client)
        await confirmed_signal(client, headers, "unlock")
        await confirmed_signal(client, headers, "whale")
        assert len(await positions(client, headers)) == 1

    async def test_every_eligible_user_trades_on_their_own_account(self, client, tokens):
        first = await trader(client, "a@example.com")
        second = await signup(client, "b@example.com")
        await add_key(client, second, "okx", "second-fake-key")
        await client.put("/api/v1/risk/profile", headers=second, json=RISK)
        await confirmed_signal(client, first)
        assert len(await positions(client, first)) == len(await positions(client, second)) == 1

    async def test_stop_loss_closes_with_a_loss(self, client, tokens):
        headers = await trader(client)
        await confirmed_signal(client, headers, "dao")
        [opened] = await positions(client, headers)
        stop = D(opened["stop_price"])
        await set_price(client, headers, "ARB", stop - D("0.001"))

        [closed] = await positions(client, headers)
        assert (closed["status"], closed["close_reason"]) == ("closed", "stop_loss")
        assert D(closed["realized_pnl_usd"]) < 0
        summary = (await client.get("/api/v1/trades/pnl", headers=headers)).json()
        assert (summary["losses"], summary["closed_trades"]) == (1, 1)

    async def test_tp1_then_breakeven_then_tp2(self, client, tokens):
        headers = await trader(client)
        await confirmed_signal(client, headers, "dao")
        [opened] = await positions(client, headers)
        entry = D(opened["entry_price"])

        await set_price(client, headers, "ARB", D(opened["tp1_price"]) + D("0.001"))
        [after_tp1] = await positions(client, headers)
        assert after_tp1["tp1_filled"] is True and after_tp1["status"] == "open"
        assert D(after_tp1["stop_price"]) >= entry
        assert D(after_tp1["remaining_amount"]) < D(opened["amount"])

        await set_price(client, headers, "ARB", D(opened["tp2_price"]) + D("0.001"))
        [done] = await positions(client, headers)
        assert (done["status"], done["close_reason"]) == ("closed", "take_profit")
        assert D(done["realized_pnl_usd"]) > 0

    async def test_trailing_stop_ratchets_up_and_not_down(self, client, tokens):
        headers = await trader(client, trailing_stop_pct="0.02", tp1_pct="0.5", tp2_pct="0.9")
        await confirmed_signal(client, headers, "dao")
        [opened] = await positions(client, headers)

        await set_price(client, headers, "ARB", D("1.2"))
        [raised] = await positions(client, headers)
        assert D(raised["stop_price"]) > D(opened["stop_price"])

        await set_price(client, headers, "ARB", D("1.19"))
        [held] = await positions(client, headers)
        assert D(held["stop_price"]) == D(raised["stop_price"])

    async def test_moved_stop_replaces_the_exchange_order(self, client, session, tokens):
        headers = await trader(client, trailing_stop_pct="0.02", tp1_pct="0.5", tp2_pct="0.9")
        await confirmed_signal(client, headers, "dao")
        await set_price(client, headers, "ARB", D("1.2"))
        rows = await session.execute(
            select(TradeOrder).where(TradeOrder.role == "stop_loss", TradeOrder.status == "open")
        )
        assert len(rows.scalars().all()) == 1

    async def test_daily_loss_limit_blocks_new_entries(self, client, tokens):
        headers = await trader(client, daily_loss_limit_pct="0.0001")
        await confirmed_signal(client, headers, "dao", "ARB")
        [opened] = await positions(client, headers)
        await set_price(client, headers, "ARB", D(opened["stop_price"]) - D("0.001"))
        await confirmed_signal(client, headers, "dao", "UNI")
        assert len(await positions(client, headers)) == 1


class TestKillSwitch:
    async def test_closes_positions_and_blocks_entries(self, client, tokens):
        headers = await trader(client)
        await confirmed_signal(client, headers)
        result = await client.post(
            "/api/v1/risk/kill-switch", headers=headers, json={"active": True}
        )
        assert result.json() == {
            "kill_switch_active": True,
            "closed": ["ARB/USDT:USDT"],
            "failed": [],
        }
        [closed] = await positions(client, headers)
        assert (closed["status"], closed["close_reason"]) == ("closed", "kill_switch")

        await confirmed_signal(client, headers, "dao", "UNI")
        assert len(await positions(client, headers)) == 1

    async def test_auto_trade_cannot_resume_while_engaged(self, client, tokens):
        headers = await trader(client)
        await client.post("/api/v1/risk/kill-switch", headers=headers, json={"active": True})
        response = await client.put("/api/v1/risk/profile", headers=headers, json=RISK)
        assert response.status_code == 409

    async def test_release_does_not_restart_trading(self, client, tokens):
        headers = await trader(client)
        await client.post("/api/v1/risk/kill-switch", headers=headers, json={"active": True})
        await client.post("/api/v1/risk/kill-switch", headers=headers, json={"active": False})
        body = (await client.get("/api/v1/risk/profile", headers=headers)).json()
        assert body["kill_switch_active"] is False
        assert body["auto_trade_enabled"] is False

    async def test_failed_close_is_reported(self, client, tokens):
        headers = await trader(client)
        await confirmed_signal(client, headers)
        get_mock_exchange("bybit", _fp(API_KEY)).fail_roles.add("close")
        result = await client.post(
            "/api/v1/risk/kill-switch", headers=headers, json={"active": True}
        )
        assert result.json()["failed"] == ["ARB/USDT:USDT"]
        [still_open] = await positions(client, headers)
        assert still_open["status"] == "open"


def _fp(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()[:16]


async def _user_with_key(session, email="u@example.com", **profile):
    from app.models import User

    user = User(email=email, password_hash="x")
    session.add(user)
    await session.flush()
    session.add(RiskProfile(user_id=user.id, auto_trade_enabled=True, **profile))
    credentials = ExchangeCredentials(API_KEY + email, "fake-secret")
    session.add(
        UserExchangeKey(
            user_id=user.id,
            exchange=Exchange.BYBIT,
            key_fingerprint="f",
            key_preview="p",
            **seal_credentials(get_cipher(), user.id, Exchange.BYBIT, credentials),
        )
    )
    await session.commit()
    return user


def _signal(token, **overrides) -> SignalEvent:
    values = dict(
        dedupe_key="sig",
        token_id=token.id,
        event_type=SignalEventType.TOKEN_UNLOCK,
        direction=SignalDirection.SHORT,
        status=SignalStatus.CONFIRMED,
        source="test",
        title="t",
        composite_score=80,
        price_move=D("0.025"),
    )
    return SignalEvent(**(values | overrides))


def _orchestrator(session, **kwargs) -> ExecutionOrchestrator:
    return ExecutionOrchestrator(session, get_settings(), get_cipher(), **kwargs)


class TestOrchestratorGuards:
    @pytest.mark.parametrize(
        "overrides",
        [
            {"status": SignalStatus.AWAITING_CONFIRMATION},
            {"status": SignalStatus.DETECTED},
            {"price_move": D("0.019")},
            {"price_move": None},
        ],
    )
    async def test_unconfirmed_signals_cannot_be_dispatched(self, session, tokens, overrides):
        await _user_with_key(session)
        signal = _signal(tokens[0], **overrides)
        session.add(signal)
        await session.commit()
        with pytest.raises(RiskViolation) as err:
            await _orchestrator(session).dispatch(signal)
        assert err.value.code == "unconfirmed_signal"

    async def test_dispatching_twice_opens_one_position(self, session, tokens):
        await _user_with_key(session)
        signal = _signal(tokens[0])
        session.add(signal)
        await session.commit()
        orchestrator = _orchestrator(session)
        await orchestrator.dispatch(signal)
        signal.status = SignalStatus.CONFIRMED
        outcomes = await orchestrator.dispatch(signal)
        assert outcomes[0].status == "duplicate"
        assert len((await session.execute(select(Position))).scalars().all()) == 1

    async def test_one_users_failure_does_not_stop_others(self, session, tokens):
        broken_id = (await _user_with_key(session, "broken@example.com")).id
        healthy_id = (await _user_with_key(session, "healthy@example.com")).id
        signal = _signal(tokens[0])
        session.add(signal)
        await session.commit()

        def factory(exchange, credentials, mode, environment="testnet"):
            if credentials.api_key.endswith("broken@example.com"):
                raise RuntimeError("venue exploded")
            from app.trading.cex_executor import create_exchange_client

            return create_exchange_client(exchange, credentials, mode, environment)

        outcomes = {
            o.user_id: o.status
            for o in await _orchestrator(session, client_factory=factory).dispatch(signal)
        }
        assert outcomes == {broken_id: "error", healthy_id: "filled"}

    async def test_unprotected_position_engages_the_kill_switch(self, session, tokens):
        user = await _user_with_key(session)
        mock = get_mock_exchange("bybit", _fp(API_KEY + user.email))
        mock.fail_roles |= {"stop_loss", "close"}
        signal = _signal(tokens[0])
        session.add(signal)
        await session.commit()
        outcomes = await _orchestrator(session).dispatch(signal)
        assert outcomes[0].status == "manual_intervention"
        await session.refresh(await session.get(RiskProfile, user.id))
        assert (await session.get(RiskProfile, user.id)).kill_switch_active is True

    async def test_failed_bracket_leaves_no_open_position(self, session, tokens):
        user = await _user_with_key(session)
        get_mock_exchange("bybit", _fp(API_KEY + user.email)).fail_roles.add("take_profit")
        signal = _signal(tokens[0])
        session.add(signal)
        await session.commit()
        outcomes = await _orchestrator(session).dispatch(signal)
        assert outcomes[0].status == "flattened"
        assert (await session.execute(select(Position))).first() is None
        assert signal.status is SignalStatus.CONFIRMED

    async def test_token_without_market_is_skipped(self, session):
        await _user_with_key(session)
        token = Token(symbol="X", name="X")
        session.add(token)
        await session.flush()
        signal = _signal(token)
        session.add(signal)
        await session.commit()
        outcomes = await _orchestrator(session).dispatch(signal)
        assert outcomes[0].reason == "no usable venue"


TOKEN_ADDRESS = "0x" + "a1" * 20
QUOTE_ADDRESS = "0x" + "b2" * 20
PAIR_ADDRESS = "0x" + "c3" * 20
ONE = 10**18


class TestDexOrchestration:
    @pytest.fixture
    def node(self) -> MockEvmProvider:
        provider = MockEvmProvider(
            421614, TOKEN_ADDRESS, QUOTE_ADDRESS, PAIR_ADDRESS, ROUTER, 100_000 * ONE, 100_000 * ONE
        )
        provider.fund(QUOTE_ADDRESS, address_of(FAKE_WALLET_KEY), 10_000 * ONE)
        return provider

    async def _setup(self, session):
        from app.models import User

        user = User(email="dex@example.com", password_hash="x")
        session.add(user)
        await session.flush()
        session.add(
            RiskProfile(user_id=user.id, auto_trade_enabled=True, trailing_stop_pct=None)
        )
        address, sealed = seal_private_key(get_cipher(), user.id, FAKE_WALLET_KEY)
        session.add(
            DexWalletConfig(
                user_id=user.id,
                chain_id=421614,
                address=address,
                private_key_enc=sealed,
                router_address=ROUTER,
            )
        )
        token = Token(
            symbol="DEXT",
            name="Dex Token",
            price_usd=D(1),
            contract_address=TOKEN_ADDRESS,
            dex_pair_address=PAIR_ADDRESS,
            dex_quote_address=QUOTE_ADDRESS,
        )
        session.add(token)
        await session.commit()
        return user, token

    def _orchestrator(self, session, node, market=None):
        async def factory(_wallet):
            return await connect_testnet(node, 421614)

        return _orchestrator(session, web3_factory=factory, market=market or MockMarketData())

    async def test_long_signal_swaps_two_percent_of_the_wallet(self, session, node):
        _, token = await self._setup(session)
        signal = _signal(token, direction=SignalDirection.LONG)
        session.add(signal)
        await session.commit()
        outcomes = await self._orchestrator(session, node).dispatch(signal)
        assert outcomes[0].status == "filled"
        position = (await session.execute(select(Position))).scalar_one()
        assert position.venue_type is VenueType.DEX
        assert position.margin_usd == D(200)
        assert node.balance(QUOTE_ADDRESS, address_of(FAKE_WALLET_KEY)) == 9_800 * ONE

    async def test_short_signal_is_not_taken_on_a_dex(self, session, node):
        _, token = await self._setup(session)
        signal = _signal(token, direction=SignalDirection.SHORT)
        session.add(signal)
        await session.commit()
        outcomes = await self._orchestrator(session, node).dispatch(signal)
        assert outcomes[0].reason == "no usable venue"
        assert node.sent == []

    async def test_thin_pool_blocks_the_swap(self, session, node):
        node.reserves[node.token_a] = node.reserves[node.token_b] = 1_000 * ONE
        _, token = await self._setup(session)
        signal = _signal(token, direction=SignalDirection.LONG)
        session.add(signal)
        await session.commit()
        outcomes = await self._orchestrator(session, node).dispatch(signal)
        assert (outcomes[0].status, outcomes[0].reason) == ("blocked", "pool_share_exceeded")
        assert node.sent == []

    async def test_software_stop_sells_the_position(self, session, node):
        _, token = await self._setup(session)
        signal = _signal(token, direction=SignalDirection.LONG)
        session.add(signal)
        await session.commit()
        market = MockMarketData()
        orchestrator = self._orchestrator(session, node, market)
        await orchestrator.dispatch(signal)
        position = (await session.execute(select(Position))).scalar_one()
        market.set_price("DEXT", position.stop_price - D("0.01"))

        await orchestrator.manage_open_positions()
        assert position.status is PositionStatus.CLOSED
        assert position.close_reason == "stop_loss"
        assert node.balance(TOKEN_ADDRESS, address_of(FAKE_WALLET_KEY)) == 0

    async def test_kill_switch_exits_dex_positions(self, session, node):
        user, token = await self._setup(session)
        signal = _signal(token, direction=SignalDirection.LONG)
        session.add(signal)
        await session.commit()
        market = MockMarketData()
        market.set_price("DEXT", D(1))
        orchestrator = self._orchestrator(session, node, market)
        await orchestrator.dispatch(signal)
        outcome = await orchestrator.activate_kill_switch(user.id)
        assert outcome == {"closed": ["DEXT/DEX"], "failed": []}


class TestNotifications:
    async def _channel(self, session, kind, target, secret=None):
        from app.models import User

        user = User(email="n@example.com", password_hash="x")
        session.add(user)
        await session.flush()
        cipher = get_cipher()
        session.add(
            NotificationChannel(
                user_id=user.id,
                kind=kind,
                label="x",
                target_enc=seal_channel_target(cipher, user.id, kind.value, target),
                signing_secret_enc=(
                    cipher.encrypt(secret, channel_context(user.id, "webhook-secret"))
                    if secret
                    else None
                ),
            )
        )
        await session.commit()
        return user

    @pytest.mark.parametrize(
        "url",
        [
            "http://example.com/hook",
            "https://127.0.0.1/hook",
            "https://[::1]/hook",
            "https://10.0.0.5/hook",
            "https://169.254.169.254/latest/meta-data",
            "ftp://example.com",
            "not a url",
        ],
    )
    async def test_ssrf_targets_are_refused(self, url):
        with pytest.raises(UnsafeUrlError):
            await validate_public_url(url)

    async def test_public_ip_literal_is_allowed(self):
        assert await validate_public_url("https://1.1.1.1/hook")

    async def test_webhook_is_signed(self, session):
        seen = {}

        def handler(request):
            seen["body"], seen["signature"] = request.content, request.headers[
                "x-sentipeggio-signature"
            ]
            return httpx.Response(200)

        user = await self._channel(
            session, NotificationKind.WEBHOOK, "https://1.1.1.1/hook", "whsec"
        )
        notifier = Notifier(get_cipher(), httpx.MockTransport(handler))
        assert await notifier.notify_user(session, user.id, "kill_switch", "m") == 1
        expected = hmac.new(b"whsec", seen["body"], hashlib.sha256).hexdigest()
        assert seen["signature"] == f"sha256={expected}" == sign_payload("whsec", seen["body"])
        assert json.loads(seen["body"])["event"] == "kill_switch"

    async def test_failed_delivery_is_contained(self, session):
        user = await self._channel(session, NotificationKind.WEBHOOK, "https://1.1.1.1/hook")
        notifier = Notifier(
            get_cipher(), httpx.MockTransport(lambda _r: httpx.Response(500))
        )
        assert await notifier.notify_user(session, user.id, "e", "m") == 0

    async def test_telegram_without_token_is_contained(self, session):
        user = await self._channel(session, NotificationKind.TELEGRAM, "12345")
        assert await Notifier(get_cipher()).notify_user(session, user.id, "e", "m") == 0

    async def test_webhook_to_private_host_is_refused_via_api(self, client):
        response = await client.post(
            "/api/v1/notifications",
            headers=await signup(client),
            json={"kind": "webhook", "label": "x", "target": "https://127.0.0.1/h"},
        )
        assert response.status_code == 422

    async def test_channel_target_is_not_returned(self, client):
        response = await client.post(
            "/api/v1/notifications",
            headers=await signup(client),
            json={"kind": "telegram", "label": "x", "target": "secret-chat-id"},
        )
        assert response.status_code == 201 and "secret-chat-id" not in response.text


class TestTokensAndDocuments:
    async def test_due_diligence_scores_missing_audit(self, client, tokens):
        body = (
            await client.get("/api/v1/tokens/ARB/due-diligence", headers=await signup(client))
        ).json()
        assert body["risk_score"] == 25
        assert body["risk_factors"][0]["label"] == "Kayıtlı audit yok"

    async def test_unknown_token(self, client):
        response = await client.get(
            "/api/v1/tokens/NOPE/due-diligence", headers=await signup(client)
        )
        assert response.status_code == 404

    async def test_ingest_text_then_search(self, client, tokens):
        headers = await signup(client)
        ingested = await client.post(
            "/api/v1/tokens/ARB/documents/text",
            headers=headers,
            json={"title": "Docs", "text": "Team vesting cliff lasts twelve months."},
        )
        assert ingested.json() == {"chunks_added": 1}
        hits = await client.get(
            "/api/v1/tokens/ARB/search", headers=headers, params={"q": "vesting cliff"}
        )
        assert "vesting" in hits.json()[0]["content"]

    async def test_corrupt_pdf_upload(self, client, tokens):
        response = await client.post(
            "/api/v1/tokens/ARB/documents/pdf",
            headers=await signup(client),
            files={"file": ("a.pdf", b"garbage", "application/pdf")},
        )
        assert response.status_code == 422

    async def test_url_ingestion_blocks_internal_hosts(self, client, tokens):
        response = await client.post(
            "/api/v1/tokens/ARB/documents/url",
            headers=await signup(client),
            json={"title": "x", "url": "https://169.254.169.254/"},
        )
        assert response.status_code == 422


class TestStreamAndJobs:
    async def test_stream_emits_new_signals(self, session, session_factory, tokens):
        session.add(_signal(tokens[0]))
        await session.commit()
        stream = signal_updates(
            session_factory, utcnow() - timedelta(minutes=1), interval=0, max_cycles=1
        )
        frames = [frame async for frame in stream]
        assert frames[0].startswith("event: signal")
        assert '"token_symbol":"ARB"' in frames[0]

    async def test_stream_keeps_alive_when_idle(self, session_factory):
        stream = signal_updates(session_factory, utcnow(), interval=0, max_cycles=1)
        assert [frame async for frame in stream] == [": keep-alive\n\n"]

    async def test_worker_tick_confirms_and_trades(self, client, session_factory, tokens):
        headers = await trader(client)
        created = await client.post(
            "/api/v1/demo/signals", headers=headers, json={"scenario": "unlock"}
        )
        assert created.json()["status"] == "awaiting_confirmation"
        runtime.get_market_data().set_price("ARB", D("0.97"))
        result = await run_tick(session_factory)
        assert result.confirmed == 1
        assert len(await positions(client, headers)) == 1

    def test_celery_app_registers_tasks(self):
        from app.worker import celery_app

        assert {"sentipeggio.tick", "sentipeggio.poll_sources"} <= set(celery_app.tasks)


class TestPnl:
    def _position(self, pnl, day) -> Position:
        return Position(
            realized_pnl_usd=D(pnl), fees_usd=D(1), closed_at=utcnow() + timedelta(days=day)
        )

    def test_summary_statistics(self):
        summary = summarize_pnl(
            [self._position(100, 0), self._position(-40, 1), self._position(-20, 2),
             self._position(60, 3)],
            open_count=2,
        )
        assert summary.total_realized_usd == D(100)
        assert summary.total_fees_usd == D(4)
        assert summary.win_rate == 0.5
        assert summary.max_drawdown_usd == D(60)
        assert summary.profit_factor == pytest.approx(160 / 60)
        assert summary.open_positions == 2
        assert [p.cumulative_pnl for p in summary.curve] == [D(100), D(60), D(40), D(100)]

    def test_empty_history(self):
        summary = summarize_pnl([], 0)
        assert summary.win_rate == 0 and summary.profit_factor is None
