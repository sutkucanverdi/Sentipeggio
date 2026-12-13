from decimal import Decimal as D

import pytest

from app.core.config import ExecutionMode
from app.models.enums import Exchange, OrderRole
from app.models.enums import SignalDirection as Dir
from app.trading.cex_executor import (
    CexExecutor,
    EntryRequest,
    ExchangeCredentials,
    ExecutionStatus,
    KeyRejected,
    client_order_id,
    create_exchange_client,
    is_binance_demo,
    is_test_client,
    validate_api_key,
)
from app.trading.mock_exchange import MockExchange, MockMarket, default_book
from app.trading.risk import ExecutionStyle, RiskLimits

SYMBOL = "ARB/USDT:USDT"
FAKE = ExchangeCredentials("fake-key", "fake-secret", "fake-pass")


def _request(direction: Dir = Dir.LONG, **overrides) -> EntryRequest:
    values = {
        "symbol": SYMBOL,
        "direction": direction,
        "leverage": 2,
        "limits": RiskLimits(),
        "idempotency_key": "signal-1:user-1",
    }
    return EntryRequest(**(values | overrides))


def _executor(**kwargs) -> tuple[MockExchange, CexExecutor]:
    client = MockExchange(**kwargs)
    return client, CexExecutor(client, Exchange.BYBIT)


class TestSandboxEnforcement:
    @pytest.mark.parametrize("exchange", list(Exchange))
    async def test_real_ccxt_clients_are_forced_into_sandbox(self, exchange):
        client = create_exchange_client(exchange, FAKE, ExecutionMode.TESTNET)
        try:
            assert is_test_client(client)
            if exchange is Exchange.BINANCE:  # Demo Trading replaced the futures testnet
                assert is_binance_demo(client)
            elif exchange is not Exchange.OKX:  # OKX flags demo trading through a header
                assert client.isSandboxModeEnabled is True
                assert "testnet" in str(client.urls["api"]).lower()
        finally:
            await client.close()

    def test_okx_sandbox_flag_is_set(self):
        client = create_exchange_client(Exchange.OKX, FAKE, ExecutionMode.TESTNET)
        assert client.options["sandboxMode"] is True

    def test_mock_mode_builds_a_mock(self):
        client = create_exchange_client(Exchange.BYBIT, FAKE, ExecutionMode.MOCK)
        assert isinstance(client, MockExchange)

    def test_credentials_do_not_leak_through_repr(self):
        assert "fake" not in repr(FAKE)


VERIFIABLE = [Exchange.BINANCE, Exchange.BYBIT, Exchange.OKX]


class TestKeyValidation:
    @pytest.mark.parametrize("exchange", VERIFIABLE)
    async def test_trade_only_key_is_accepted(self, exchange):
        client = MockExchange(exchange_id=exchange.value)
        permissions = await validate_api_key(client, exchange)
        assert permissions.verified and permissions.can_trade and not permissions.can_withdraw

    @pytest.mark.parametrize("exchange", VERIFIABLE)
    async def test_withdraw_enabled_key_is_refused(self, exchange):
        client = MockExchange(exchange_id=exchange.value, can_withdraw=True)
        with pytest.raises(KeyRejected) as err:
            await validate_api_key(client, exchange)
        assert err.value.code == "withdraw_enabled"

    @pytest.mark.parametrize("exchange", VERIFIABLE)
    async def test_read_only_key_is_refused(self, exchange):
        client = MockExchange(exchange_id=exchange.value, can_trade=False)
        with pytest.raises(KeyRejected) as err:
            await validate_api_key(client, exchange)
        assert err.value.code == "trade_disabled"

    async def test_binance_internal_transfer_counts_as_withdrawal(self):
        client = MockExchange(exchange_id="binance")

        async def restrictions(params=None):
            return {"enableInternalTransfer": True, "enableFutures": True}

        client.sapi_get_account_apirestrictions = restrictions
        with pytest.raises(KeyRejected) as err:
            await validate_api_key(client, Exchange.BINANCE)
        assert err.value.code == "withdraw_enabled"

    async def test_invalid_credentials_are_refused(self):
        client = MockExchange(exchange_id="okx", auth_valid=False)
        with pytest.raises(KeyRejected) as err:
            await validate_api_key(client, Exchange.OKX)
        assert err.value.code == "invalid_credentials"

    @pytest.mark.parametrize(
        ("overrides", "code"),
        [
            ({"okx_account_level": "1"}, "spot_only_account"),
            ({"okx_position_mode": "long_short_mode"}, "hedge_position_mode"),
        ],
    )
    async def test_okx_account_must_support_one_way_perpetuals(self, overrides, code):
        client = MockExchange(exchange_id="okx", **overrides)
        with pytest.raises(KeyRejected) as err:
            await validate_api_key(client, Exchange.OKX)
        assert err.value.code == code

    async def test_okx_account_settings_are_recorded(self):
        permissions = await validate_api_key(MockExchange(exchange_id="okx"), Exchange.OKX)
        assert permissions.detail["acctLv"] == "2"
        assert permissions.detail["posMode"] == "net_mode"

    async def test_okx_environment_mismatch_is_named(self):
        from ccxt.base.errors import AuthenticationError

        client = MockExchange(exchange_id="okx")

        async def mismatch(params=None):
            raise AuthenticationError(
                'okx {"msg":"APIKey does not match current environment.","code":"50101"}'
            )

        client.private_get_account_config = mismatch
        with pytest.raises(KeyRejected) as err:
            await validate_api_key(client, Exchange.OKX)
        assert err.value.code == "wrong_environment"

    async def test_gate_key_is_refused_because_scope_is_unknowable(self):
        with pytest.raises(KeyRejected) as err:
            await validate_api_key(MockExchange(exchange_id="gate"), Exchange.GATE)
        assert err.value.code == "permissions_unverifiable"

    async def test_sandbox_override_marks_the_key_unverified(self):
        client = MockExchange(exchange_id="gate")
        permissions = await validate_api_key(client, Exchange.GATE, allow_unverified_sandbox=True)
        assert permissions.verified is False

    async def test_malformed_permission_response_is_refused(self):
        client = MockExchange(exchange_id="okx")

        async def broken(params=None):
            return {"data": []}

        client.private_get_account_config = broken
        with pytest.raises(KeyRejected) as err:
            await validate_api_key(client, Exchange.OKX)
        assert err.value.code == "validation_failed"

    async def test_mock_flow_can_demonstrate_rejection(self):
        client = create_exchange_client(
            Exchange.BYBIT, ExchangeCredentials("demo-withdraw-key", "s"), ExecutionMode.MOCK
        )
        with pytest.raises(KeyRejected):
            await validate_api_key(client, Exchange.BYBIT)


class TestOpenPosition:
    async def test_long_entry_with_full_bracket(self):
        client, executor = _executor()
        result = await executor.open_position(_request())

        assert result.status is ExecutionStatus.FILLED
        assert result.depth.style is ExecutionStyle.MARKET
        assert client.leverage[SYMBOL] == 2
        assert [o.role for o in result.orders] == [
            OrderRole.ENTRY,
            OrderRole.STOP_LOSS,
            OrderRole.TAKE_PROFIT,
            OrderRole.TAKE_PROFIT,
        ]
        assert all(o["reduceOnly"] for o in client.created[1:])
        assert all(o["side"] == "sell" for o in client.created[1:])

    async def test_margin_respects_two_percent(self):
        _, executor = _executor()
        result = await executor.open_position(_request())
        assert result.size.margin <= D(200)
        assert result.size.notional == result.size.margin * 2

    async def test_short_entry_mirrors_the_bracket(self):
        client, executor = _executor()
        result = await executor.open_position(_request(Dir.SHORT))
        assert client.created[0]["side"] == "sell"
        assert all(o["side"] == "buy" for o in client.created[1:])
        assert result.bracket.stop_price > result.average_price
        assert all(tp.price < result.average_price for tp in result.bracket.take_profits)

    async def test_bracket_is_built_from_the_actual_fill_price(self):
        _, executor = _executor()
        result = await executor.open_position(_request())
        expected = result.average_price * D("0.97")
        assert abs(result.bracket.stop_price - expected) <= D("0.0001")

    async def test_bracket_amounts_cover_the_position(self):
        client, executor = _executor()
        await executor.open_position(_request())
        stop, tp1, tp2 = client.created[1:]
        assert D(str(stop["amount"])) == D(str(client.created[0]["filled"]))
        assert D(str(tp1["amount"])) + D(str(tp2["amount"])) == D(str(stop["amount"]))

    async def test_contract_size_converts_amounts(self):
        markets = {SYMBOL: MockMarket(mid=1.0, contract_size=10.0, amount_step="1")}
        client, executor = _executor(markets_config=markets)
        result = await executor.open_position(_request())
        assert client.created[0]["amount"] * 10 == float(result.size.amount)
        assert result.filled_base == result.size.amount
        assert result.size.margin <= D(200)

    async def test_thin_book_uses_ioc_limit_and_brackets_only_the_fill(self):
        client, executor = _executor()
        client.books[SYMBOL] = {
            "bids": [[0.9999, 250], [0.98, 10_000]],
            "asks": [[1.0001, 250], [1.02, 10_000]],
        }
        result = await executor.open_position(_request())
        entry = client.created[0]
        assert result.depth.style is ExecutionStyle.LIMIT
        assert entry["params"]["timeInForce"] == "IOC"
        assert D(str(client.created[1]["amount"])) == D(250)
        assert result.status is ExecutionStatus.FILLED

    async def test_fill_without_average_is_re_read_and_bracketed(self):
        client, executor = _executor()
        create = client.create_order

        async def ack_without_average(*args, **kwargs):
            reply = dict(await create(*args, **kwargs))
            reply["average"] = None
            return reply

        client.create_order = ack_without_average
        result = await executor.open_position(_request(Dir.SHORT))
        assert result.status is ExecutionStatus.FILLED
        assert result.average_price is not None
        assert [o.role for o in result.orders][1] is OrderRole.STOP_LOSS

    async def test_fill_that_never_reports_a_price_still_gets_its_bracket(self):
        client, executor = _executor()
        create, fetch = client.create_order, client.fetch_order

        async def ack_without_average(*args, **kwargs):
            reply = dict(await create(*args, **kwargs))
            reply["average"] = None
            return reply

        async def read_without_average(*args, **kwargs):
            reply = dict(await fetch(*args, **kwargs))
            reply["average"] = None
            return reply

        client.create_order = ack_without_average
        client.fetch_order = read_without_average
        result = await executor.open_position(_request())
        assert result.status is ExecutionStatus.FILLED
        assert abs(result.average_price - D(1)) <= D("0.001")
        assert [o.role for o in result.orders] == [
            OrderRole.ENTRY,
            OrderRole.STOP_LOSS,
            OrderRole.TAKE_PROFIT,
            OrderRole.TAKE_PROFIT,
        ]

    async def test_resting_limit_entry_waits_untouched(self):
        client, executor = _executor()
        placed = await executor.place_limit_entry(_request(), D("0.95"))
        assert placed.status is ExecutionStatus.PENDING
        entry = client.created[0]
        assert (entry["type"], entry["params"]["timeInForce"]) == ("limit", "GTC")
        assert len(client.created) == 1
        waiting = await executor.resume_limit_entry(_request(), entry["id"], D("0.95"))
        assert waiting is None

    async def test_partial_fill_cancels_the_rest_and_brackets_the_part(self):
        client, executor = _executor()
        await executor.place_limit_entry(_request(), D("0.95"))
        entry = client.orders[client.created[0]["id"]]
        half = entry["amount"] / 2
        entry["filled"], entry["average"] = half, 0.95
        result = await executor.resume_limit_entry(_request(), entry["id"], D("0.95"))
        assert result.status is ExecutionStatus.FILLED
        assert client.orders[entry["id"]]["status"] == "canceled"
        stop = client.created[1]
        assert D(str(stop["amount"])) == D(str(half))
        assert abs(result.bracket.stop_price - D("0.95") * D("0.97")) <= D("0.0001")

    async def test_a_limit_far_through_the_market_is_refused(self):
        client, executor = _executor()
        result = await executor.place_limit_entry(_request(), D("100000"))
        assert (result.status, result.reason) == (
            ExecutionStatus.REJECTED, "limit_through_market"
        )
        short = await executor.place_limit_entry(_request(Dir.SHORT), D("0.5"))
        assert short.reason == "limit_through_market"
        assert client.created == []

    async def test_no_depth_means_no_order(self):
        client, executor = _executor()
        client.books[SYMBOL] = {"bids": [[0.9999, 1]], "asks": [[1.0001, 1]]}
        result = await executor.open_position(_request())
        assert result.status is ExecutionStatus.REJECTED
        assert result.reason.startswith("depth:")
        assert client.created == []

    async def test_empty_book_means_no_order(self):
        client, executor = _executor()
        client.books[SYMBOL] = {"bids": [], "asks": []}
        result = await executor.open_position(_request())
        assert (result.status, result.reason) == (ExecutionStatus.REJECTED, "order_book_empty")

    async def test_ioc_limit_that_gets_nothing_leaves_no_bracket(self):
        client, executor = _executor()
        real = client._fill_from_book

        def no_fill(order, params):
            order["status"] = "canceled"

        client._fill_from_book = no_fill
        client.books[SYMBOL] = {
            "bids": [[0.9999, 250], [0.98, 10_000]],
            "asks": [[1.0001, 250], [1.02, 10_000]],
        }
        result = await executor.open_position(_request())
        client._fill_from_book = real
        assert result.status is ExecutionStatus.NO_FILL
        assert len(client.created) == 1

    async def test_zero_balance_is_rejected_before_any_order(self):
        client, executor = _executor(balance=D(0))
        result = await executor.open_position(_request())
        assert (result.status, result.reason) == (ExecutionStatus.REJECTED, "no_equity")
        assert client.created == []

    async def test_client_ids_are_deterministic_and_venue_safe(self):
        first = client_order_id("sig:user", "entry")
        assert first == client_order_id("sig:user", "entry")
        assert first != client_order_id("sig:user", "stop")
        assert first.isalnum() and len(first) <= 32


class TestFailureHandling:
    async def test_failed_stop_closes_the_position(self):
        client, executor = _executor(fail_roles={"stop_loss"})
        result = await executor.open_position(_request())
        assert result.status is ExecutionStatus.FLATTENED
        assert "bracket_failed" in result.reason
        assert client.positions == {}

    async def test_failed_take_profit_closes_and_cancels_placed_legs(self):
        client, executor = _executor(fail_roles={"take_profit"})
        result = await executor.open_position(_request())
        assert result.status is ExecutionStatus.FLATTENED
        assert client.positions == {}
        assert await client.fetch_open_orders(SYMBOL) == []

    async def test_failed_close_escalates_to_manual_intervention(self):
        client, executor = _executor(fail_roles={"stop_loss", "close"})
        result = await executor.open_position(_request())
        assert result.status is ExecutionStatus.MANUAL_INTERVENTION
        assert SYMBOL in client.positions

    async def test_timeout_after_acceptance_is_recovered_without_resending(self):
        client, executor = _executor(network_faults=["ambiguous"])
        result = await executor.open_position(_request())
        entries = [o for o in client.created if o["role"] == "entry"]
        assert len(entries) == 1
        assert result.status is ExecutionStatus.FILLED

    async def test_lost_order_is_reported_and_not_resent(self):
        client, executor = _executor(network_faults=["lost"])
        result = await executor.open_position(_request())
        assert (result.status, result.reason) == (
            ExecutionStatus.REJECTED,
            "entry_state_unknown",
        )
        assert client.created == []

    async def test_insufficient_margin_is_reported(self):
        client, executor = _executor()
        real_balance = client.fetch_balance
        client.balance = D(1)

        async def inflated(params=None):
            return {"USDT": {"total": 10_000.0}}

        client.fetch_balance = inflated
        result = await executor.open_position(_request())
        client.fetch_balance = real_balance
        assert result.reason == "entry_failed: InsufficientFunds"
        assert client.positions == {}


class TestPositionManagement:
    async def test_replace_stop_places_new_before_canceling_old(self):
        client, executor = _executor()
        result = await executor.open_position(_request())
        old_stop = next(o for o in result.orders if o.role is OrderRole.STOP_LOSS)

        calls: list[str] = []
        real_create, real_cancel = client.create_order, client.cancel_order

        async def create(*args, **kwargs):
            calls.append("create")
            return await real_create(*args, **kwargs)

        async def cancel(*args, **kwargs):
            calls.append("cancel")
            return await real_cancel(*args, **kwargs)

        client.create_order, client.cancel_order = create, cancel
        new_id = await executor.replace_stop(
            SYMBOL, Dir.LONG, old_stop.amount, old_stop.external_id, D("0.99"), "k"
        )
        assert calls == ["create", "cancel"]
        assert client.orders[new_id]["status"] == "open"
        assert client.orders[old_stop.external_id]["status"] == "canceled"

    async def test_kill_switch_closes_everything(self):
        client, executor = _executor()
        await executor.open_position(_request())
        await executor.open_position(
            _request(Dir.SHORT, symbol="UNI/USDT:USDT", idempotency_key="s2")
        )
        outcome = await executor.flatten_all()
        assert sorted(outcome["closed"]) == ["ARB/USDT:USDT", "UNI/USDT:USDT"]
        assert outcome["failed"] == []
        assert client.positions == {}
        assert await client.fetch_open_orders() == []

    async def test_kill_switch_works_without_cancel_all_support(self):
        client = MockExchange(exchange_id="okx")
        executor = CexExecutor(client, Exchange.OKX)
        await executor.open_position(_request())
        assert client.has["cancelAllOrders"] is False
        await executor.flatten_all()
        assert await client.fetch_open_orders() == []

    async def test_kill_switch_reports_failures(self):
        client, executor = _executor()
        await executor.open_position(_request())
        client.fail_roles.add("close")
        outcome = await executor.flatten_all()
        assert outcome == {"closed": [], "failed": [SYMBOL]}


def test_default_book_shape():
    book = default_book(100.0)
    assert len(book["bids"]) == len(book["asks"]) == 10
    assert book["bids"][0][0] < 100.0 < book["asks"][0][0]
