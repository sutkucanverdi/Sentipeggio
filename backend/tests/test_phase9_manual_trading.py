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


async def manual(http, headers, symbol="ARB", direction="long", leverage=1, request_id=None):
    return await http.post(
        "/api/v1/trades/manual",
        headers=headers,
        json={
            "symbol": symbol,
            "direction": direction,
            "leverage": leverage,
            "request_id": request_id or uuid.uuid4().hex,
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
        assert (await manual(client, headers, leverage=4)).status_code == 422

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
