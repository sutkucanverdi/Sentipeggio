"""Binance USDT-M futures on testnet and live, per-key environments, and the new ceilings.

Nothing here reaches a venue: real ccxt clients are only constructed (no request is sent
by the constructor) and every call that would go out is replaced by a fake.
"""

from decimal import Decimal as D
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from ccxt.base.errors import AuthenticationError, NotSupported, PermissionDenied
from sqlalchemy import select

from app.core.config import ExecutionMode, Settings, get_settings
from app.core.constants import (
    DEFAULT_MAX_CAPITAL_PER_TRADE,
    DEFAULT_MAX_LEVERAGE,
    HARD_MAX_CAPITAL_PER_TRADE,
    HARD_MAX_LEVERAGE,
)
from app.core.crypto import fingerprint, get_cipher
from app.models import RiskProfile, Token, TradeOrder, User, UserExchangeKey
from app.models.enums import Exchange, SignalDirection
from app.services.orchestrator import ExecutionOrchestrator, seal_credentials
from app.trading import cex_executor
from app.trading.cex_executor import (
    CexExecutor,
    EntryRequest,
    ExchangeCredentials,
    ExchangeSafetyError,
    ExecutionStatus,
    KeyRejected,
    LiveTradingDisabled,
    create_exchange_client,
    is_binance_demo,
    validate_api_key,
)
from app.trading.mock_exchange import MockExchange, MockMarket, get_mock_exchange
from app.trading.risk import RiskLimits, RiskViolation
from tests.test_phase5_platform import (  # noqa: F401
    API_KEY,
    RISK,
    clean_runtime,
    client,
    signup,
    tokens,
)

FAKE = ExchangeCredentials("fake-key", "fake-secret")
SYMBOL = "BTC/USDT:USDT"
DEMO_FAPI = "https://demo-fapi.binance.com/fapi/v1"


@pytest.fixture
def live_enabled(monkeypatch):
    """Turn LIVE_TRADING_ENABLED on the way the app reads it, then restore it."""
    monkeypatch.setenv("LIVE_TRADING_ENABLED", "true")
    get_settings.cache_clear()
    yield get_settings()
    monkeypatch.undo()
    get_settings.cache_clear()


def _binance_mock(**kwargs) -> MockExchange:
    return MockExchange(exchange_id="binance", **kwargs)


# Client construction ----------------------------------------------------------------
class TestEnvironments:
    async def test_live_is_refused_while_disabled(self):
        assert get_settings().live_trading_enabled is False
        for mode in (ExecutionMode.TESTNET, ExecutionMode.MOCK):
            with pytest.raises(LiveTradingDisabled):
                create_exchange_client(Exchange.BINANCE, FAKE, mode, "live")

    async def test_live_is_allowed_when_enabled_and_never_in_sandbox(self, live_enabled):
        ccxt_client = create_exchange_client(Exchange.BINANCE, FAKE, ExecutionMode.TESTNET, "live")
        try:
            assert not ccxt_client.isSandboxModeEnabled
            assert ccxt_client.urls["api"]["fapiPrivate"].startswith("https://fapi.binance.com")
            assert not is_binance_demo(ccxt_client)
        finally:
            await ccxt_client.close()

    @pytest.mark.parametrize("enabled", [False, True])
    async def test_testnet_keys_always_run_in_the_sandbox(self, monkeypatch, enabled):
        monkeypatch.setattr(
            cex_executor, "get_settings", lambda: SimpleNamespace(live_trading_enabled=enabled)
        )
        ccxt_client = create_exchange_client(Exchange.BINANCE, FAKE, ExecutionMode.TESTNET)
        try:
            assert ccxt_client.urls["api"]["fapiPrivate"] == DEMO_FAPI
            assert "sapi" not in ccxt_client.urls["api"]
            assert is_binance_demo(ccxt_client)
        finally:
            await ccxt_client.close()

    async def test_demo_with_a_live_endpoint_is_not_trusted(self):
        ccxt_client = create_exchange_client(Exchange.BINANCE, FAKE, ExecutionMode.TESTNET)
        try:
            ccxt_client.urls["api"]["fapiPrivate"] = "https://fapi.binance.com/fapi/v1"
            assert not is_binance_demo(ccxt_client)
            ccxt_client.urls["api"]["fapiPrivate"] = "https://demo-fapi.binance.com.evil.io/v1"
            assert not is_binance_demo(ccxt_client)
        finally:
            await ccxt_client.close()

    async def test_a_live_client_in_demo_trading_is_refused(self, monkeypatch, live_enabled):
        import ccxt.async_support as ccxt_async

        class SneakyDemo(ccxt_async.binance):
            def __init__(self, config):
                super().__init__(config)
                self.enable_demo_trading(True)

        monkeypatch.setattr(ccxt_async, "binance", SneakyDemo)
        with pytest.raises(ExchangeSafetyError):
            create_exchange_client(Exchange.BINANCE, FAKE, ExecutionMode.TESTNET, "live")

    def test_unknown_environment_is_refused(self):
        with pytest.raises(ExchangeSafetyError):
            create_exchange_client(Exchange.BINANCE, FAKE, ExecutionMode.TESTNET, "mainnet")

    async def test_a_live_client_that_claims_sandbox_is_refused(self, monkeypatch, live_enabled):
        import ccxt.async_support as ccxt_async

        class SneakySandbox(ccxt_async.binance):
            def __init__(self, config):
                super().__init__(config)
                self.set_sandbox_mode(True)

        monkeypatch.setattr(ccxt_async, "binance", SneakySandbox)
        with pytest.raises(ExchangeSafetyError):
            create_exchange_client(Exchange.BINANCE, FAKE, ExecutionMode.TESTNET, "live")


# Key validation ---------------------------------------------------------------------
class TestBinanceLivePermissions:
    async def test_a_clean_futures_key_is_accepted(self):
        permissions = await validate_api_key(_binance_mock(), Exchange.BINANCE, environment="live")
        assert permissions.verified is True and permissions.can_withdraw is False
        assert permissions.detail["position_mode"] == "one_way"
        assert "warning" not in permissions.detail

    @pytest.mark.parametrize(
        "venue",
        [
            {"can_withdraw": True},
            {"internal_transfer": True},
        ],
    )
    async def test_withdrawal_or_internal_transfer_is_refused(self, venue):
        with pytest.raises(KeyRejected) as err:
            await validate_api_key(_binance_mock(**venue), Exchange.BINANCE, environment="live")
        assert err.value.code == "withdraw_enabled"

    async def test_a_key_without_futures_is_refused(self):
        venue = _binance_mock(futures_enabled=False)
        with pytest.raises(KeyRejected) as err:
            await validate_api_key(venue, Exchange.BINANCE, environment="live")
        assert err.value.code == "futures_disabled"
        assert "Futures" in err.value.message

    async def test_no_ip_restriction_is_accepted_with_a_warning(self):
        venue = _binance_mock(ip_restrict=False)
        permissions = await validate_api_key(venue, Exchange.BINANCE, environment="live")
        assert "IP" in permissions.detail["warning"]

    async def test_live_never_falls_back_to_an_unverified_key(self):
        venue = _binance_mock()
        venue.sapi_get_account_apirestrictions = AsyncMock(side_effect=NotSupported("no sapi"))
        with pytest.raises(KeyRejected) as err:
            await validate_api_key(
                venue, Exchange.BINANCE, allow_unverified_sandbox=True, environment="live"
            )
        assert err.value.code == "permissions_unverifiable"

    async def test_hedge_mode_is_refused(self):
        with pytest.raises(KeyRejected) as err:
            await validate_api_key(
                _binance_mock(hedge_mode=True), Exchange.BINANCE, environment="live"
            )
        assert err.value.code == "binance_hedge_mode"
        assert "One-way" in err.value.message


class TestBinanceTestnetKeys:
    def _testnet_client(self, balance=None, hedged=False):
        ccxt_client = create_exchange_client(Exchange.BINANCE, FAKE, ExecutionMode.TESTNET)
        ccxt_client.fetch_balance = AsyncMock(
            return_value={"USDT": {"total": 5000, "free": 5000}}, side_effect=balance
        )
        ccxt_client.fetch_position_mode = AsyncMock(return_value={"hedged": hedged})
        ccxt_client.sapi_get_account_apirestrictions = AsyncMock()
        return ccxt_client

    async def test_accepted_without_the_permission_endpoint(self):
        ccxt_client = self._testnet_client()
        try:
            permissions = await validate_api_key(ccxt_client, Exchange.BINANCE)
        finally:
            await ccxt_client.close()
        assert (permissions.verified, permissions.can_withdraw) == (False, False)
        assert "demo trading" in permissions.detail["note"]
        ccxt_client.sapi_get_account_apirestrictions.assert_not_awaited()
        ccxt_client.fetch_balance.assert_awaited_once()

    async def test_a_key_that_cannot_read_futures_is_refused(self):
        ccxt_client = self._testnet_client(balance=PermissionDenied("-2015"))
        try:
            with pytest.raises(KeyRejected) as err:
                await validate_api_key(ccxt_client, Exchange.BINANCE)
        finally:
            await ccxt_client.close()
        assert err.value.code == "futures_disabled"

    async def test_hedge_mode_is_refused_on_testnet_too(self):
        ccxt_client = self._testnet_client(hedged=True)
        try:
            with pytest.raises(KeyRejected) as err:
                await validate_api_key(ccxt_client, Exchange.BINANCE)
        finally:
            await ccxt_client.close()
        assert err.value.code == "binance_hedge_mode"


# Executor: Binance futures specifics ------------------------------------------------
def _binance_executor(**kwargs) -> tuple[MockExchange, CexExecutor]:
    venue = _binance_mock(**kwargs)
    return venue, CexExecutor(venue, Exchange.BINANCE)


def _entry(**kwargs) -> EntryRequest:
    values = dict(
        symbol=SYMBOL,
        direction=SignalDirection.LONG,
        leverage=3,
        limits=RiskLimits(),
        idempotency_key="phase16",
    )
    return EntryRequest(**(values | kwargs))


class TestBinanceExecution:
    async def test_bracketed_entry_sets_isolated_margin_and_leverage(self):
        venue, executor = _binance_executor()
        result = await executor.open_position(_entry())
        assert result.status is ExecutionStatus.FILLED, result.reason
        assert venue.margin_modes[SYMBOL] == "isolated"
        assert venue.leverage[SYMBOL] == 3
        legs = venue.created[1:]
        assert [leg["role"] for leg in legs] == ["stop_loss", "take_profit", "take_profit"]
        assert all(leg["params"]["reduceOnly"] is True for leg in legs)
        assert not any("closePosition" in leg["params"] for leg in legs)

    async def test_margin_already_isolated_is_tolerated(self):
        venue, executor = _binance_executor()
        venue.margin_modes[SYMBOL] = "isolated"
        result = await executor.open_position(_entry())
        assert result.status is ExecutionStatus.FILLED, result.reason

    async def test_margin_switch_refused_by_binance_does_not_block_the_trade(self):
        venue, executor = _binance_executor()
        from ccxt.base.errors import ExchangeError

        venue.set_margin_mode = AsyncMock(side_effect=ExchangeError("-4048 position exists"))
        result = await executor.open_position(_entry())
        assert result.status is ExecutionStatus.FILLED, result.reason

    async def test_hedge_mode_account_is_refused_before_any_order(self):
        venue, executor = _binance_executor(hedge_mode=True)
        result = await executor.open_position(_entry())
        assert (result.status, result.reason) == (ExecutionStatus.REJECTED, "binance_hedge_mode")
        assert venue.created == []

    async def test_below_the_venue_minimum_is_refused_before_any_order(self):
        venue, executor = _binance_executor()
        market = venue.market

        def strict(symbol):
            data = market(symbol)
            data["limits"]["cost"]["min"] = 1_000_000.0
            return data

        venue.market = strict
        result = await executor.open_position(_entry())
        assert (result.status, result.reason) == (ExecutionStatus.REJECTED, "size_too_small")
        assert venue.created == []

    async def test_triggered_algo_leg_reports_the_fill_of_its_market_order(self):
        venue, executor = _binance_executor()
        venue.fetch_order = AsyncMock(
            side_effect=[
                {"id": "algo-1", "status": "closed", "amount": 0.01, "filled": 0,
                 "average": None, "info": {"actualOrderId": "777"}},
                {"id": "777", "status": "closed", "filled": 0.01, "average": 95_000.0},
            ]
        )
        order = await executor.fetch_bracket_order("algo-1", SYMBOL)
        assert (order["status"], order["filled"], order["average"]) == ("closed", 0.01, 95_000.0)
        assert venue.fetch_order.await_args_list[0].args[2] == {"trigger": True}
        assert venue.fetch_order.await_args_list[1].args == ("777", SYMBOL)

    async def test_triggered_algo_leg_with_unknown_fill_stays_open(self):
        venue, executor = _binance_executor()
        venue.fetch_order = AsyncMock(
            return_value={"id": "algo-1", "status": "closed", "average": None, "info": {}}
        )
        assert (await executor.fetch_bracket_order("algo-1", SYMBOL))["status"] == "open"

    async def test_triggered_leg_that_closed_nothing_is_cancelled(self):
        venue, executor = _binance_executor()
        venue.fetch_order = AsyncMock(
            side_effect=[
                {"id": "a", "status": "closed", "average": None, "info": {"actualOrderId": 9}},
                {"id": "9", "status": "expired", "filled": 0, "average": None},
            ]
        )
        assert (await executor.fetch_bracket_order("a", SYMBOL))["status"] == "canceled"


# Orchestrator -----------------------------------------------------------------------
async def _user_and_key(session, environment="testnet", email="live@example.com"):
    user = User(email=email, password_hash="x")
    session.add(user)
    await session.flush()
    session.add(RiskProfile(user_id=user.id, auto_trade_enabled=True))
    credentials = ExchangeCredentials(API_KEY + email, "fake-secret")
    key = UserExchangeKey(
        user_id=user.id,
        exchange=Exchange.BINANCE,
        environment=environment,
        key_fingerprint="f",
        key_preview="p",
        **seal_credentials(get_cipher(), user.id, Exchange.BINANCE, credentials),
    )
    session.add(key)
    btc = await session.scalar(select(Token).where(Token.symbol == "BTC"))
    if btc is None:
        btc = Token(symbol="BTC", name="Bitcoin", price_usd=D(95_000), cex_symbol=SYMBOL)
        session.add(btc)
    await session.commit()
    return user, key, btc


class RecordingFactory:
    """Stands in for create_exchange_client and records the environment it was asked for."""

    def __init__(self) -> None:
        self.environments: list[str] = []
        self.venue = _binance_mock(
            markets_config={SYMBOL: MockMarket(mid=95_000.0, amount_step="0.001", price_tick="0.1")}
        )

    def __call__(self, exchange, credentials, mode, environment="testnet"):
        self.environments.append(environment)
        return self.venue


def _settings(**overrides) -> Settings:
    return get_settings().model_copy(update=overrides)


class TestOrchestratorEnvironments:
    @pytest.mark.parametrize("environment", ["testnet", "live"])
    async def test_orders_record_the_keys_environment(self, session, environment):
        user, _, btc = await _user_and_key(session, environment)
        factory = RecordingFactory()
        orchestrator = ExecutionOrchestrator(
            session,
            _settings(execution_mode=ExecutionMode.TESTNET, live_trading_enabled=True),
            get_cipher(),
            client_factory=factory,
        )
        outcome = await orchestrator.open_manual(
            user.id, btc, SignalDirection.LONG, 2, "req-phase16"
        )
        assert outcome.status == "filled", outcome.reason
        assert set(factory.environments) == {environment}
        modes = (await session.execute(select(TradeOrder.execution_mode))).scalars().all()
        assert modes and set(modes) == {environment}

    async def test_mock_mode_records_mock(self, session):
        user, _, btc = await _user_and_key(session)
        orchestrator = ExecutionOrchestrator(session, get_settings(), get_cipher())
        outcome = await orchestrator.open_manual(user.id, btc, SignalDirection.SHORT, 1, "req-m1")
        assert outcome.status == "filled", outcome.reason
        modes = (await session.execute(select(TradeOrder.execution_mode))).scalars().all()
        assert set(modes) == {"mock"}

    async def test_a_live_key_cannot_trade_while_live_is_disabled(self, session):
        user, _, btc = await _user_and_key(session, "live")
        factory = RecordingFactory()
        orchestrator = ExecutionOrchestrator(
            session, _settings(execution_mode=ExecutionMode.TESTNET), get_cipher(),
            client_factory=factory,
        )
        with pytest.raises(RiskViolation) as err:
            await orchestrator.open_manual(user.id, btc, SignalDirection.LONG, 1, "req-l1")
        assert err.value.code == "live_disabled"
        assert factory.environments == []


class TestAccountEquity:
    async def test_equity_of_the_active_key(self, session):
        user, _, _ = await _user_and_key(session)
        orchestrator = ExecutionOrchestrator(session, get_settings(), get_cipher())
        assert await orchestrator.account_equity(user.id) == D(10_000)

    async def test_none_without_a_key(self, session):
        user = User(email="nokey@example.com", password_hash="x")
        session.add(user)
        await session.commit()
        orchestrator = ExecutionOrchestrator(session, get_settings(), get_cipher())
        assert await orchestrator.account_equity(user.id) is None

    async def test_none_for_a_live_key_while_disabled(self, session):
        user, _, _ = await _user_and_key(session, "live")
        orchestrator = ExecutionOrchestrator(session, get_settings(), get_cipher())
        assert await orchestrator.account_equity(user.id) is None

    async def test_none_when_the_venue_refuses(self, session):
        user, _, _ = await _user_and_key(session)
        venue = get_mock_exchange("binance", fingerprint(API_KEY + "live@example.com"))
        venue.fetch_balance = AsyncMock(side_effect=AuthenticationError("-2015"))
        orchestrator = ExecutionOrchestrator(session, get_settings(), get_cipher())
        assert await orchestrator.account_equity(user.id) is None


# API --------------------------------------------------------------------------------
async def _add_key(http, headers, environment=None, exchange="binance", api_key=API_KEY):
    body = {"exchange": exchange, "api_key": api_key, "api_secret": "fake-secret"}
    if environment is not None:
        body["environment"] = environment
    return await http.post("/api/v1/exchange-keys", headers=headers, json=body)


class TestExchangeKeyApi:
    async def test_keys_default_to_testnet(self, client, session):  # noqa: F811
        response = await _add_key(client, await signup(client))
        assert response.status_code == 201, response.text
        assert response.json()["environment"] == "testnet"
        assert (await session.execute(select(UserExchangeKey))).scalar_one().environment == (
            "testnet"
        )

    async def test_live_key_while_disabled_is_refused(self, client, session):  # noqa: F811
        response = await _add_key(client, await signup(client), "live")
        assert response.status_code == 422
        detail = response.json()["detail"]
        assert detail["code"] == "live_disabled"
        assert "Gerçek para" in detail["message"]
        assert (await session.execute(select(UserExchangeKey))).first() is None

    async def test_live_key_is_accepted_when_enabled(self, client, live_enabled):  # noqa: F811
        response = await _add_key(client, await signup(client), "live")
        assert response.status_code == 201, response.text
        body = response.json()
        assert body["environment"] == "live"
        assert body["permissions"]["verified"] is True

    async def test_live_binance_key_without_futures_is_refused(
        self, client, live_enabled  # noqa: F811
    ):
        headers = await signup(client)
        venue = get_mock_exchange("binance", fingerprint(API_KEY))
        venue.futures_enabled = False
        response = await _add_key(client, headers, "live")
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "futures_disabled"

    async def test_unknown_environment_is_a_validation_error(self, client):  # noqa: F811
        response = await _add_key(client, await signup(client), "mainnet")
        assert response.status_code == 422

    async def test_system_reports_the_live_flag(self, client):  # noqa: F811
        body = (await client.get("/api/v1/system")).json()
        assert body["live_trading_enabled"] is False


class TestAccountEndpoint:
    async def _key(self, http, headers) -> str:
        response = await _add_key(http, headers)
        assert response.status_code == 201, response.text
        return response.json()["id"]

    async def test_shape(self, client):  # noqa: F811
        headers = await signup(client)
        key_id = await self._key(client, headers)
        venue = get_mock_exchange("binance", fingerprint(API_KEY))
        venue.positions = {}
        venue.fetch_positions = AsyncMock(
            return_value=[
                {"symbol": SYMBOL, "side": "long", "contracts": 0.01, "entryPrice": 95000,
                 "unrealizedPnl": 12.5},
                {"symbol": "ETH/USDT:USDT", "side": None, "contracts": 0},
            ]
        )
        response = await client.get(f"/api/v1/exchange-keys/{key_id}/account", headers=headers)
        assert response.status_code == 200, response.text
        body = response.json()
        assert set(body) == {
            "exchange", "environment", "equity_usdt", "available_usdt", "positions", "checked_at"
        }
        assert (body["exchange"], body["environment"]) == ("binance", "testnet")
        assert D(body["equity_usdt"]) == D(10_000) and D(body["available_usdt"]) == D(10_000)
        assert body["positions"] == [
            {"symbol": SYMBOL, "side": "long", "contracts": "0.01", "entry_price": "95000",
             "unrealized_pnl": "12.5", "tracked": False}
        ]

    @pytest.mark.parametrize(
        ("error", "code", "words"),
        [
            (AuthenticationError("-2015 Invalid API-key"), "invalid_credentials", "kabul etmedi"),
            (PermissionDenied("futures"), "futures_permission_missing", "vadeli işlem"),
        ],
    )
    async def test_venue_refusal_is_a_turkish_502(self, client, error, code, words):  # noqa: F811
        headers = await signup(client)
        key_id = await self._key(client, headers)
        venue = get_mock_exchange("binance", fingerprint(API_KEY))
        venue.fetch_balance = AsyncMock(side_effect=error)
        response = await client.get(f"/api/v1/exchange-keys/{key_id}/account", headers=headers)
        assert response.status_code == 502
        detail = response.json()["detail"]
        assert detail["code"] == code and words in detail["message"]
        assert "fake-secret" not in response.text

    async def test_someone_elses_key_is_not_found(self, client):  # noqa: F811
        key_id = await self._key(client, await signup(client))
        stranger = await signup(client, "stranger@example.com")
        response = await client.get(f"/api/v1/exchange-keys/{key_id}/account", headers=stranger)
        assert response.status_code == 404

    async def test_live_key_after_the_flag_is_turned_off(
        self, client, monkeypatch  # noqa: F811
    ):
        monkeypatch.setenv("LIVE_TRADING_ENABLED", "true")
        get_settings.cache_clear()
        try:
            headers = await signup(client)
            response = await _add_key(client, headers, "live")
            assert response.status_code == 201, response.text
            key_id = response.json()["id"]
        finally:
            monkeypatch.delenv("LIVE_TRADING_ENABLED")
            get_settings.cache_clear()
        response = await client.get(f"/api/v1/exchange-keys/{key_id}/account", headers=headers)
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "live_disabled"


# Ceilings ---------------------------------------------------------------------------
class TestCeilings:
    def test_defaults_stay_conservative(self):
        limits = RiskLimits()
        assert (limits.max_capital_per_trade, limits.max_leverage) == (D("0.02"), 3)
        assert (limits.max_open_positions, limits.daily_loss_limit_pct) == (3, D("0.05"))
        assert (DEFAULT_MAX_CAPITAL_PER_TRADE, DEFAULT_MAX_LEVERAGE) == (D("0.02"), 3)

    def test_the_user_may_loosen_up_to_the_hard_ceiling(self):
        assert (HARD_MAX_CAPITAL_PER_TRADE, HARD_MAX_LEVERAGE) == (D("0.05"), 5)
        limits = RiskLimits(max_capital_per_trade=D("0.05"), max_leverage=5)
        assert limits.max_leverage == 5

    async def test_risk_api_accepts_the_ceiling(self, client):  # noqa: F811
        headers = await signup(client)
        response = await client.put(
            "/api/v1/risk/profile",
            headers=headers,
            json=RISK | {"max_capital_per_trade": "0.05", "max_leverage": 5},
        )
        assert response.status_code == 200, response.text
        assert response.json()["max_leverage"] == 5

    async def test_new_accounts_start_at_the_defaults(self, client):  # noqa: F811
        body = (await client.get("/api/v1/risk/profile", headers=await signup(client))).json()
        assert (D(body["max_capital_per_trade"]), body["max_leverage"]) == (D("0.02"), 3)
        assert body["max_open_positions"] == 3

