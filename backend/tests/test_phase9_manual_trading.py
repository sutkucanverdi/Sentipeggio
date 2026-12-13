"""Manual trades, closing one position, and the candles behind the position chart."""

import uuid
from decimal import Decimal as D

import pytest

from app.core.crypto import fingerprint
from app.intelligence.market_data import MockMarketData
from app.models import Token
from app.trading.mock_exchange import get_mock_exchange
from tests.test_phase5_platform import (  # noqa: F401
    API_KEY,
    clean_runtime,
    client,
    confirmed_signal,
    positions,
    set_price,
    signup,
    tokens,
    trader,
)


async def manual(
    http, headers, symbol="ARB", direction="long", leverage=1, request_id=None, **levels
):
    return await http.post(
        "/api/v1/trades/manual",
        headers=headers,
        json={
            "symbol": symbol,
            "direction": direction,
            "leverage": leverage,
            "request_id": request_id or uuid.uuid4().hex,
            **levels,
        },
    )


def _exchange():
    return get_mock_exchange("bybit", fingerprint(API_KEY))


class TestManualOpen:
    async def test_opens_a_bracketed_trade_even_with_auto_trading_off(self, client, tokens):  # noqa: F811
        headers = await trader(client, auto_trade_enabled=False)
        response = await manual(client, headers, direction="short")
        body = response.json()
        assert response.status_code == 200, body
        assert body["status"] == "filled"
        position = body["position"]
        assert position["direction"] == "short" and position["signal_id"] is None
        assert D(position["stop_price"]) > D(position["entry_price"])
        assert D(position["tp1_price"]) < D(position["entry_price"])

        orders = (await client.get("/api/v1/trades/orders", headers=headers)).json()
        assert sorted(o["role"] for o in orders) == [
            "entry",
            "stop_loss",
            "take_profit",
            "take_profit",
        ]

    async def test_size_and_leverage_stay_inside_the_caps(self, client, tokens):  # noqa: F811
        headers = await trader(client, max_leverage=2)
        body = (await manual(client, headers, leverage=3)).json()
        position = body["position"]
        assert position["leverage"] == 2
        assert D(position["margin_usd"]) <= D(10_000) * D("0.02") * D("1.01")

    async def test_leverage_above_the_platform_cap_is_refused(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        assert (await manual(client, headers, leverage=6)).status_code == 422

    async def test_kill_switch_blocks_manual_trades(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        await client.post("/api/v1/risk/kill-switch", headers=headers, json={"active": True})
        body = (await manual(client, headers)).json()
        assert (body["status"], body["reason"]) == ("blocked", "kill_switch")
        assert await positions(client, headers) == []

    async def test_one_position_per_market_still_applies(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        assert (await manual(client, headers)).json()["status"] == "filled"
        second = (await manual(client, headers, direction="short")).json()
        assert (second["status"], second["reason"]) == ("blocked", "duplicate_position")

    async def test_open_position_limit_still_applies(self, client, tokens):  # noqa: F811
        headers = await trader(client, max_open_positions=1)
        assert (await manual(client, headers, symbol="ARB")).json()["status"] == "filled"
        body = (await manual(client, headers, symbol="UNI")).json()
        assert (body["status"], body["reason"]) == ("blocked", "max_positions")

    async def test_a_retried_click_opens_only_one_trade(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        first = (await manual(client, headers, request_id="same-click-123")).json()
        again = (await manual(client, headers, request_id="same-click-123")).json()
        assert first["status"] == "filled" and again["status"] == "duplicate"
        assert len(await positions(client, headers)) == 1

    async def test_without_an_exchange_key_it_explains_why(self, client, tokens):  # noqa: F811
        headers = await signup(client)
        response = await manual(client, headers)
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "no_exchange_key"

    async def test_unknown_token_is_404(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        assert (await manual(client, headers, symbol="NOPE")).status_code == 404


class TestManualLevels:
    async def test_chosen_margin_stop_and_take_profits_are_used(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        body = (
            await manual(
                client, headers, margin_usdt="50", stop_loss_pct="0.05",
                tp1_pct="0.04", tp2_pct="0.08",
            )
        ).json()
        assert body["status"] == "filled", body
        position = body["position"]
        entry = D(position["entry_price"])
        assert abs(D(position["margin_usd"]) - D(50)) <= D("0.5")
        assert abs(D(position["stop_price"]) / entry - D("0.95")) <= D("0.001")
        assert abs(D(position["tp1_price"]) / entry - D("1.04")) <= D("0.001")
        assert abs(D(position["tp2_price"]) / entry - D("1.08")) <= D("0.001")

    async def test_short_levels_mirror(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        body = (
            await manual(client, headers, direction="short", stop_loss_pct="0.02", tp1_pct="0.03",
                         tp2_pct="0.06")
        ).json()
        position = body["position"]
        entry = D(position["entry_price"])
        assert abs(D(position["stop_price"]) / entry - D("1.02")) <= D("0.001")
        assert abs(D(position["tp2_price"]) / entry - D("0.94")) <= D("0.001")

    async def test_margin_above_the_cap_is_refused(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        body = (await manual(client, headers, margin_usdt="500")).json()
        assert (body["status"], body["reason"]) == ("blocked", "capital_limit")
        assert await positions(client, headers) == []

    async def test_take_profits_must_ascend(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        body = (await manual(client, headers, tp1_pct="0.08", tp2_pct="0.04")).json()
        assert (body["status"], body["reason"]) == ("blocked", "take_profit_order")

    async def test_a_stop_past_liquidation_is_refused(self, client, tokens):  # noqa: F811
        headers = await trader(client, max_leverage=3)
        body = (await manual(client, headers, leverage=3, stop_loss_pct="0.4")).json()
        assert body["reason"] == "stop_beyond_liquidation"
        assert await positions(client, headers) == []

    async def test_a_missing_stop_cannot_be_sent(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        assert (await manual(client, headers, stop_loss_pct="0")).status_code == 422


async def pending(http, headers) -> list[dict]:
    return (await http.get("/api/v1/trades/orders/pending", headers=headers)).json()


class TestLimitEntry:
    async def test_rests_until_the_price_comes_then_gets_its_bracket(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        body = (await manual(client, headers, limit_price="0.95", stop_loss_pct="0.04")).json()
        assert (body["status"], body["reason"], body["position"]) == (
            "pending", "waiting_for_fill", None
        )
        assert await positions(client, headers) == []
        [waiting] = await pending(client, headers)
        assert waiting["direction"] == "long" and D(waiting["price"]) == D("0.95")
        assert D(waiting["stop_loss_pct"]) == D("0.04")

        await set_price(client, headers, "ARB", D("0.94"))
        [position] = await positions(client, headers)
        assert D(position["entry_price"]) == D("0.95")
        assert abs(D(position["stop_price"]) - D("0.95") * D("0.96")) <= D("0.0001")
        assert await pending(client, headers) == []
        orders = (await client.get("/api/v1/trades/orders", headers=headers)).json()
        assert sorted((o["role"], o["status"]) for o in orders) == [
            ("entry", "filled"),
            ("stop_loss", "open"),
            ("take_profit", "open"),
            ("take_profit", "open"),
        ]

    async def test_a_limit_through_the_market_fills_at_once(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        body = (await manual(client, headers, limit_price="1.003")).json()
        assert body["status"] == "filled" and body["position"] is not None
        assert await pending(client, headers) == []

    async def test_a_limit_far_through_the_market_is_refused(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        body = (await manual(client, headers, limit_price="1.2")).json()
        assert body["reason"] == "limit_through_market"
        assert await pending(client, headers) == [] and await positions(client, headers) == []

    async def test_cancel_withdraws_it(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        await manual(client, headers, direction="short", limit_price="1.10")
        [waiting] = await pending(client, headers)
        response = await client.post(
            f"/api/v1/trades/orders/{waiting['id']}/cancel", headers=headers
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "no_fill"
        assert await pending(client, headers) == []
        await set_price(client, headers, "ARB", D("1.2"))
        assert await positions(client, headers) == []
        again = await client.post(f"/api/v1/trades/orders/{waiting['id']}/cancel", headers=headers)
        assert again.json()["detail"]["code"] == "not_pending"

    async def test_a_waiting_entry_counts_as_a_position(self, client, tokens):  # noqa: F811
        headers = await trader(client, max_open_positions=1)
        await manual(client, headers, limit_price="0.9")
        same = (await manual(client, headers)).json()
        assert (same["status"], same["reason"]) == ("blocked", "duplicate_position")
        other = (await manual(client, headers, symbol="UNI")).json()
        assert (other["status"], other["reason"]) == ("blocked", "max_positions")

    async def test_the_kill_switch_withdraws_waiting_entries(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        await manual(client, headers, limit_price="0.9")
        await client.post("/api/v1/risk/kill-switch", headers=headers, json={"active": True})
        assert await pending(client, headers) == []
        await set_price(client, headers, "ARB", D("0.8"))
        assert await positions(client, headers) == []

    async def test_someone_elses_order_cannot_be_cancelled(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        await manual(client, headers, limit_price="0.9")
        [waiting] = await pending(client, headers)
        other = await signup(client, email="other@example.com")
        response = await client.post(f"/api/v1/trades/orders/{waiting['id']}/cancel", headers=other)
        assert response.status_code == 404
        assert len(await pending(client, headers)) == 1


class TestCloseOne:
    async def test_closes_only_the_chosen_position(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        arb = (await manual(client, headers, symbol="ARB")).json()["position"]
        uni = (await manual(client, headers, symbol="UNI", direction="short")).json()["position"]

        await set_price(client, headers, "ARB", "1.02")
        response = await client.post(f"/api/v1/trades/positions/{arb['id']}/close", headers=headers)
        closed = response.json()
        assert response.status_code == 200, closed
        assert (closed["status"], closed["close_reason"]) == ("closed", "manual")
        assert D(closed["remaining_amount"]) == 0
        # Long from ~1.00, out near 1.02, minus fees: a gain.
        assert D(closed["realized_pnl_usd"]) > 0 and D(closed["fees_usd"]) > 0

        venue = _exchange()
        left = venue.positions.get("ARB/USDT:USDT")
        assert left is None or left.contracts == 0
        assert not [
            o
            for o in venue.orders.values()
            if o["symbol"] == "ARB/USDT:USDT" and o["status"] == "open"
        ]
        still = {p["id"]: p["status"] for p in await positions(client, headers)}
        assert still[uni["id"]] == "open"

        orders = (await client.get("/api/v1/trades/orders", headers=headers)).json()
        arb_orders = [o for o in orders if o["symbol"] == "ARB/USDT:USDT"]
        assert all(o["status"] != "open" for o in arb_orders)

    async def test_a_position_the_stop_already_closed_books_the_stop(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        position = (await manual(client, headers)).json()["position"]
        # Move straight through the stop on the venue only; the app has not seen it yet.
        _exchange().set_mark("ARB/USDT:USDT", float(D(position["stop_price"]) * D("0.99")))
        closed = (
            await client.post(f"/api/v1/trades/positions/{position['id']}/close", headers=headers)
        ).json()
        assert (closed["status"], closed["close_reason"]) == ("closed", "stop_loss")
        assert D(closed["realized_pnl_usd"]) < 0

    async def test_cannot_close_twice_or_someone_elses(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        position = (await manual(client, headers)).json()["position"]
        path = f"/api/v1/trades/positions/{position['id']}/close"

        other = await signup(client, "other@example.com")
        assert (await client.post(path, headers=other)).status_code == 404
        assert (await client.post(path, headers=headers)).status_code == 200
        again = await client.post(path, headers=headers)
        assert again.status_code == 409
        assert again.json()["detail"]["code"] == "position_closed"

    async def test_signal_positions_can_be_closed_too(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        await confirmed_signal(client, headers)
        [position] = await positions(client, headers)
        assert position["signal_id"] is not None
        response = await client.post(
            f"/api/v1/trades/positions/{position['id']}/close", headers=headers
        )
        assert response.json()["close_reason"] == "manual"


class TestCandles:
    async def test_mock_candles_end_at_the_current_price(self, client, tokens):  # noqa: F811
        headers = await signup(client)
        await set_price(client, headers, "ARB", "1.25")
        response = await client.get(
            "/api/v1/tokens/ARB/candles", headers=headers, params={"timeframe": "1h", "limit": 50}
        )
        body = response.json()
        assert response.status_code == 200, body
        assert body["simulated"] is True and body["timeframe"] == "1h"
        candles = body["candles"]
        assert len(candles) == 50
        assert D(candles[-1]["close"]) == D("1.25")
        for candle in candles:
            assert D(candle["low"]) <= min(D(candle["open"]), D(candle["close"]))
            assert D(candle["high"]) >= max(D(candle["open"]), D(candle["close"]))
        times = [c["time"] for c in candles]
        assert times == sorted(times)

    async def test_mock_candles_are_stable_between_calls(self):
        token = Token(symbol="ARB", name="Arbitrum", price_usd=D(1))
        market = MockMarketData()
        first = await market.candles(token, "4h", 30)
        second = await market.candles(token, "4h", 30)
        assert first == second

    @pytest.mark.parametrize("params", [{"timeframe": "3m"}, {"limit": 5}, {"limit": 1000}])
    async def test_bad_parameters_are_refused(self, client, tokens, params):  # noqa: F811
        headers = await signup(client)
        response = await client.get("/api/v1/tokens/ARB/candles", headers=headers, params=params)
        assert response.status_code == 422


async def test_a_position_the_venue_forgot_still_closes(client, tokens):  # noqa: F811
    headers = await trader(client)
    position = (await manual(client, headers)).json()["position"]
    venue = _exchange()
    # The venue has lost both the position and its orders (e.g. a restarted demo).
    venue.positions.clear()
    venue.orders.clear()
    response = await client.post(
        f"/api/v1/trades/positions/{position['id']}/close", headers=headers
    )
    closed = response.json()
    assert response.status_code == 200, closed
    assert (closed["status"], closed["close_reason"]) == ("closed", "manual")
    orders = (await client.get("/api/v1/trades/orders", headers=headers)).json()
    assert all(o["status"] != "open" for o in orders)


async def close_part(http, headers, position_id, fraction, request_id=None):
    return await http.post(
        f"/api/v1/trades/positions/{position_id}/close",
        headers=headers,
        json={"fraction": str(fraction), "request_id": request_id or uuid.uuid4().hex},
    )


def _open_legs(symbol="ARB/USDT:USDT"):
    return sorted(
        (o["role"], D(str(o["amount"])))
        for o in _exchange().orders.values()
        if o["symbol"] == symbol and o["status"] == "open"
    )


class TestPartialClose:
    async def test_half_closes_and_the_bracket_shrinks_to_the_rest(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        position = (await manual(client, headers)).json()["position"]
        held = _exchange().positions["ARB/USDT:USDT"].contracts

        await set_price(client, headers, "ARB", "1.02")
        response = await close_part(client, headers, position["id"], "0.5")
        body = response.json()
        assert response.status_code == 200, body
        assert body["status"] == "open"
        assert D(body["remaining_amount"]) == D(position["amount"]) / 2
        assert D(body["realized_pnl_usd"]) > 0

        rest = _exchange().positions["ARB/USDT:USDT"].contracts
        assert rest == held / 2
        legs = _open_legs()
        # One stop for everything left and take-profits that add up to it.
        assert [role for role, _ in legs] == ["stop_loss", "take_profit", "take_profit"]
        assert legs[0][1] == rest
        assert legs[1][1] + legs[2][1] == rest

        orders = (await client.get("/api/v1/trades/orders", headers=headers)).json()
        assert [o["role"] for o in orders if o["status"] == "filled"].count("close") == 1
        assert sum(1 for o in orders if o["status"] == "open") == 3

    async def test_the_same_click_twice_closes_once(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        position = (await manual(client, headers)).json()["position"]
        first = (await close_part(client, headers, position["id"], "0.25", "click-abc-1")).json()
        again = (await close_part(client, headers, position["id"], "0.25", "click-abc-1")).json()
        assert first["remaining_amount"] == again["remaining_amount"]
        assert D(again["remaining_amount"]) == D(position["amount"]) * D("0.75")

    async def test_a_quarter_then_the_rest(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        position = (await manual(client, headers)).json()["position"]
        await close_part(client, headers, position["id"], "0.25")
        closed = (await close_part(client, headers, position["id"], "1")).json()
        assert (closed["status"], closed["close_reason"]) == ("closed", "manual")
        assert _open_legs() == []

    async def test_a_part_that_rounds_to_nothing_is_refused(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        position = (await manual(client, headers)).json()["position"]
        response = await close_part(client, headers, position["id"], "0.0000001")
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "size_too_small"

    async def test_a_position_changed_on_the_venue_is_not_guessed(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        position = (await manual(client, headers)).json()["position"]
        # Take-profit 1 fills on the venue before the app has synced.
        _exchange().set_mark("ARB/USDT:USDT", float(D(position["tp1_price"]) * D("1.001")))
        response = await close_part(client, headers, position["id"], "0.5")
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "position_changed"


class TestLiveMarks:
    async def test_unrealized_result_follows_the_price(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        long = (await manual(client, headers, symbol="ARB")).json()["position"]
        short = (await manual(client, headers, symbol="UNI", direction="short")).json()["position"]
        await set_price(client, headers, "ARB", "1.03")
        await set_price(client, headers, "UNI", "8.12")  # against the short, above its stop

        marks = {
            m["id"]: m
            for m in (await client.get("/api/v1/trades/positions/live", headers=headers)).json()
        }
        assert D(marks[long["id"]]["last_price"]) == D("1.03")
        assert D(marks[long["id"]]["unrealized_pnl_usd"]) > 0
        assert D(marks[short["id"]]["unrealized_pnl_usd"]) < 0
        assert D(marks[long["id"]]["return_on_margin"]) > 0

    async def test_fees_are_counted_at_an_unchanged_price(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        position = (await manual(client, headers)).json()["position"]
        [mark] = (await client.get("/api/v1/trades/positions/live", headers=headers)).json()
        assert mark["id"] == position["id"]
        # Entry ~ mid plus half the spread, so at an unchanged mid the trade is a small loss.
        assert D(mark["unrealized_pnl_usd"]) < 0


class TestHistory:
    async def test_orders_filter_by_market_and_full_close_is_recorded(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        arb = (await manual(client, headers, symbol="ARB")).json()["position"]
        await manual(client, headers, symbol="UNI")
        await client.post(f"/api/v1/trades/positions/{arb['id']}/close", headers=headers)

        orders = (
            await client.get(
                "/api/v1/trades/orders", headers=headers, params={"symbol": "ARB/USDT:USDT"}
            )
        ).json()
        assert {o["symbol"] for o in orders} == {"ARB/USDT:USDT"}
        closes = [o for o in orders if o["role"] == "close"]
        assert len(closes) == 1 and closes[0]["status"] == "filled"
        assert closes[0]["position_id"] == arb["id"] and closes[0]["avg_fill_price"]


async def test_kill_switch_exits_are_kept_in_the_order_history(client, tokens):  # noqa: F811
    headers = await trader(client)
    position = (await manual(client, headers)).json()["position"]
    await client.post("/api/v1/risk/kill-switch", headers=headers, json={"active": True})
    orders = (await client.get("/api/v1/trades/orders", headers=headers)).json()
    [close] = [o for o in orders if o["role"] == "close"]
    assert close["position_id"] == position["id"] and close["status"] == "filled"
    assert all(o["status"] != "open" for o in orders)


async def test_partial_close_splits_take_profits_on_contract_markets(client, tokens):  # noqa: F811
    """On OKX one ETH contract is 0.1 ETH; the take-profit split must still be half/half."""
    from app.trading.mock_exchange import MockMarket

    headers = await trader(client)
    _exchange().markets_config["ARB/USDT:USDT"] = MockMarket(
        mid=1.0, contract_size=0.1, amount_step="0.01"
    )
    position = (await manual(client, headers)).json()["position"]
    response = await close_part(client, headers, position["id"], "0.5")
    assert response.status_code == 200, response.text
    rest = _exchange().positions["ARB/USDT:USDT"].contracts
    legs = _open_legs()
    assert [role for role, _ in legs] == ["stop_loss", "take_profit", "take_profit"]
    assert legs[0][1] == rest
    assert legs[1][1] == legs[2][1] == rest / 2
