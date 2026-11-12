"""Trading safety: concurrent requests, entries that hang, leverage errors, DEX exits."""

import asyncio
from decimal import Decimal as D

import pytest
from ccxt.base.errors import BadRequest, ExchangeError
from sqlalchemy import select

import tests.test_phase5_platform as platform
from app.dex.wallet import address_of
from app.intelligence.market_data import MockMarketData
from app.models import Position, TradeOrder
from app.models.enums import Exchange, OrderRole, PositionStatus
from app.models.enums import SignalDirection as Dir
from app.trading import cex_executor
from app.trading.cex_executor import CexExecutor, EntryRequest, ExecutionStatus
from app.trading.mock_exchange import MockExchange
from app.trading.risk import RiskLimits
from tests.test_phase5_platform import (  # noqa: F401
    clean_runtime,
    client,
    positions,
    tokens,
    trader,
)
from tests.test_phase9_manual_trading import _exchange, close_part, manual

SYMBOL = "ARB/USDT:USDT"


def _executor(**kwargs) -> tuple[MockExchange, CexExecutor]:
    venue = MockExchange(**kwargs)
    return venue, CexExecutor(venue, Exchange.BYBIT)


def _request(**overrides) -> EntryRequest:
    values = {
        "symbol": SYMBOL,
        "direction": Dir.LONG,
        "leverage": 2,
        "limits": RiskLimits(),
        "idempotency_key": "signal-1:user-1",
    }
    return EntryRequest(**(values | overrides))


def _venue_orders(venue: MockExchange, role: str) -> list[dict]:
    return [o for o in venue.orders.values() if o["role"] == role]


class TestConcurrentRequests:
    async def test_two_opens_on_one_market_make_one_position(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        responses = await asyncio.gather(manual(client, headers), manual(client, headers))
        outcomes = sorted((r.json()["status"], r.json()["reason"]) for r in responses)
        assert outcomes == [("blocked", "duplicate_position"), ("filled", "")]
        assert len(await positions(client, headers)) == 1
        assert len(_venue_orders(_exchange(), "entry")) == 1

    async def test_two_opens_cannot_exceed_the_position_limit(self, client, tokens):  # noqa: F811
        headers = await trader(client, max_open_positions=1)
        responses = await asyncio.gather(
            manual(client, headers, symbol="ARB"), manual(client, headers, symbol="UNI")
        )
        outcomes = sorted((r.json()["status"], r.json()["reason"]) for r in responses)
        assert outcomes == [("blocked", "max_positions"), ("filled", "")]
        assert len(await positions(client, headers)) == 1

    async def test_the_same_click_sent_twice_at_once_opens_one_trade(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        responses = await asyncio.gather(
            manual(client, headers, request_id="double-click-1"),
            manual(client, headers, request_id="double-click-1"),
        )
        assert sorted(r.json()["status"] for r in responses) == ["duplicate", "filled"]
        assert len(await positions(client, headers)) == 1

    async def test_two_closes_at_once_exit_the_position_once(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        position = (await manual(client, headers)).json()["position"]
        path = f"/api/v1/trades/positions/{position['id']}/close"
        responses = await asyncio.gather(
            client.post(path, headers=headers), client.post(path, headers=headers)
        )
        assert sorted(r.status_code for r in responses) == [200, 409]
        assert len(_venue_orders(_exchange(), "close")) == 1

    async def test_a_partial_and_a_full_close_at_once_do_not_overlap(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        position = (await manual(client, headers)).json()["position"]
        await asyncio.gather(
            close_part(client, headers, position["id"], "0.5"),
            close_part(client, headers, position["id"], "1"),
        )
        [after] = await positions(client, headers)
        assert after["status"] == "closed" and D(after["remaining_amount"]) == 0
        venue = _exchange()
        assert SYMBOL not in venue.positions
        assert not [o for o in venue.orders.values() if o["status"] == "open"]
        # Whatever the order, the closes add up to exactly what was held.
        closed = sum(D(str(o["filled"])) for o in _venue_orders(venue, "close"))
        assert closed == D(position["amount"])


class TestEntryThatDoesNotFinish:
    @pytest.fixture(autouse=True)
    def few_polls(self, monkeypatch):
        monkeypatch.setattr(cex_executor, "_FILL_POLL_ATTEMPTS", 1)

    async def test_the_rest_is_cancelled_and_the_bracket_covers_the_fill(self):
        venue, executor = _executor(stuck_entry_fill=D("0.4"))
        result = await executor.open_position(_request())

        [entry] = _venue_orders(venue, "entry")
        assert entry["status"] == "canceled"
        filled = D(str(entry["filled"]))
        assert 0 < filled < D(str(entry["amount"]))
        assert result.status is ExecutionStatus.FILLED
        assert "cancelled after a timeout" in result.reason
        assert result.filled_base == filled == venue.positions[SYMBOL].contracts

        legs = {o.role: [] for o in result.orders}
        for order in result.orders:
            legs[order.role].append(order)
        assert legs[OrderRole.ENTRY][0].status == "canceled"
        assert legs[OrderRole.STOP_LOSS][0].amount == filled
        assert sum(o.amount for o in legs[OrderRole.TAKE_PROFIT]) == filled

    async def test_an_entry_with_no_fill_is_cancelled_too(self):
        venue, executor = _executor(stuck_entry_fill=D(0))
        result = await executor.open_position(_request())
        assert result.status is ExecutionStatus.NO_FILL
        assert "cancelled after a timeout" in result.reason
        assert [o["status"] for o in venue.orders.values()] == ["canceled"]
        assert venue.positions == {}

    async def test_a_cancel_that_fails_is_reported(self):
        venue, executor = _executor(stuck_entry_fill=D("0.4"))

        async def refuse(*_args, **_kwargs):
            raise ExchangeError("cancel refused")

        venue.cancel_order = refuse
        result = await executor.open_position(_request())
        # The filled part still gets its bracket; the reason flags the live remainder.
        assert result.status is ExecutionStatus.FILLED
        assert "cancel unconfirmed" in result.reason
        [stop] = [o for o in result.orders if o.role is OrderRole.STOP_LOSS]
        assert stop.amount == venue.positions[SYMBOL].contracts

    async def test_the_recorded_position_matches_the_fill(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        _exchange().stuck_entry_fill = D("0.5")
        body = (await manual(client, headers)).json()
        assert body["status"] == "filled" and "cancelled after a timeout" in body["reason"]
        held = _exchange().positions[SYMBOL].contracts
        assert D(body["position"]["amount"]) == held
        assert _venue_orders(_exchange(), "entry")[0]["status"] == "canceled"


class TestLeverageErrors:
    async def test_a_refused_leverage_change_rejects_before_any_order(self):
        venue, executor = _executor()

        async def refuse(*_args, **_kwargs):
            raise ExchangeError("leverage not allowed")

        venue.set_leverage = refuse
        result = await executor.open_position(_request())
        assert result.status is ExecutionStatus.REJECTED
        assert result.reason == "leverage_failed: ExchangeError"
        assert venue.created == [] and result.orders == []

    async def test_leverage_already_set_is_not_an_error(self):
        venue, executor = _executor()

        async def unchanged(*_args, **_kwargs):
            raise BadRequest('bybit {"retCode":110043,"retMsg":"leverage not modified"}')

        venue.set_leverage = unchanged
        result = await executor.open_position(_request())
        assert result.status is ExecutionStatus.FILLED

    async def test_a_manual_trade_reports_it_instead_of_failing(self, client, tokens):  # noqa: F811
        headers = await trader(client)

        async def refuse(*_args, **_kwargs):
            raise ExchangeError("leverage not allowed")

        _exchange().set_leverage = refuse
        response = await manual(client, headers)
        body = response.json()
        assert response.status_code == 200, body
        assert (body["status"], body["reason"]) == ("rejected", "leverage_failed: ExchangeError")
        assert await positions(client, headers) == [] and _exchange().created == []


class TestDexExitPrice:
    async def test_profit_is_booked_from_what_the_pool_paid(self, session):
        helper = platform.TestDexOrchestration()
        node = platform.MockEvmProvider(
            421614,
            platform.TOKEN_ADDRESS,
            platform.QUOTE_ADDRESS,
            platform.PAIR_ADDRESS,
            platform.ROUTER,
            100_000 * platform.ONE,
            100_000 * platform.ONE,
        )
        wallet = address_of(platform.FAKE_WALLET_KEY)
        node.fund(platform.QUOTE_ADDRESS, wallet, 10_000 * platform.ONE)
        _, token = await helper._setup(session)
        signal = platform._signal(token, direction=Dir.LONG)
        session.add(signal)
        await session.commit()
        market = MockMarketData()
        orchestrator = helper._orchestrator(session, node, market)
        await orchestrator.dispatch(signal)
        position = (await session.execute(select(Position))).scalar_one()

        # The feed says +50%, but the pool has not moved: selling there pays about 1.0.
        market.set_price("DEXT", D("1.5"))
        await orchestrator.manage_open_positions()
        assert (position.status, position.close_reason) == (PositionStatus.CLOSED, "take_profit")

        wallet_change = D(node.balance(platform.QUOTE_ADDRESS, wallet)) / platform.ONE - 10_000
        assert wallet_change < 0  # two pool fees and slippage, no real gain
        assert abs(position.realized_pnl_usd - wallet_change) < D("0.000001")
        exit_order = (
            await session.execute(select(TradeOrder).where(TradeOrder.role == OrderRole.CLOSE))
        ).scalar_one()
        assert exit_order.avg_fill_price < position.entry_price < D("1.5")
