"""Exchange acknowledgements are not fills; failed exits must retain protection."""

from decimal import Decimal as D

import pytest
from ccxt.base.errors import ExchangeError

from app.models.enums import SignalDirection
from app.trading.cex_executor import ExecutionStatus
from app.trading.risk import RiskViolation
from tests.test_phase2_cex import SYMBOL, _executor, _request

# Use the real HTTP routes, database and exchange, replacing only the venue response.
from tests.test_phase5_platform import (  # noqa: F401
    clean_runtime,
    client,
    positions,
    tokens,
    trader,
)
from tests.test_phase9_manual_trading import (
    _exchange,
    _open_legs,
    close_part,
    manual,
)


@pytest.mark.parametrize("operation", ["close", "reduce", "flatten"])
@pytest.mark.parametrize("reply", ["reject", "zero", "unknown", "false_fill"])
async def test_unconfirmed_exit_keeps_position_and_protection(operation, reply):
    venue_client, executor = _executor()
    await executor.open_position(_request())
    before = await executor.live_contracts(SYMBOL)
    protection_ids = {o["id"] for o in await venue_client.fetch_open_orders(SYMBOL)}

    async def unfilled(*args, **kwargs):
        if reply == "reject":
            raise ExchangeError("close rejected")
        return {"id": "ack", "status": "open", "average": None,
                "filled": None if reply == "unknown" else float(before) if reply == "false_fill"
                else 0}

    venue_client.create_order = unfilled
    if operation == "flatten":
        assert await executor.flatten_all() == {"closed": [], "failed": [SYMBOL]}
    else:
        with pytest.raises((ExchangeError, RiskViolation)):
            if operation == "close":
                await executor.close_market(SYMBOL)
            else:
                await executor.reduce(SYMBOL, SignalDirection.LONG, before / 2, "reduce-test")
    assert await executor.live_contracts(SYMBOL) == before
    assert {o["id"] for o in await venue_client.fetch_open_orders(SYMBOL)} == protection_ids


async def test_failed_bracket_does_not_call_zero_fill_flattened():
    venue_client, executor = _executor()
    venue_client.fail_roles.add("stop_loss")
    create = venue_client.create_order

    async def acknowledge_exit(symbol, kind, side, amount, price=None, params=None):
        if (params or {}).get("reduceOnly") and not (params or {}).get("takeProfitPrice"):
            if not (params or {}).get("stopLossPrice"):
                return {"id": "ack", "status": "open", "filled": 0, "average": None}
        return await create(symbol, kind, side, amount, price, params)

    venue_client.create_order = acknowledge_exit
    result = await executor.open_position(_request())
    assert result.status == ExecutionStatus.MANUAL_INTERVENTION
    assert await executor.live_contracts(SYMBOL) > 0


@pytest.mark.parametrize("operation", ["close", "reduce", "kill"])
async def test_api_does_not_book_an_unfilled_exit(client, tokens, operation):  # noqa: F811
    headers = await trader(client)
    opened = (await manual(client, headers)).json()["position"]
    venue = _exchange()

    async def ack(*args, **kwargs):
        return {"id": "ack", "status": "open", "filled": 0, "average": None}

    venue.create_order = ack
    if operation == "close":
        response = await client.post(
            f"/api/v1/trades/positions/{opened['id']}/close", headers=headers
        )
        assert response.status_code == 409
    elif operation == "reduce":
        assert (await close_part(client, headers, opened["id"], "0.5")).status_code == 409
    else:
        response = await client.post(
            "/api/v1/risk/kill-switch", headers=headers, json={"active": True}
        )
        assert response.json()["closed"] == []
        assert response.json()["failed"] == [SYMBOL]
    [remaining] = await positions(client, headers)
    assert remaining["status"] == "open"
    assert remaining["remaining_amount"] == opened["remaining_amount"]
    assert len(_open_legs()) == 3


async def test_partial_fill_protects_actual_not_requested_remainder(client, tokens):  # noqa: F811
    headers = await trader(client)
    opened = (await manual(client, headers)).json()["position"]
    venue = _exchange()
    held = venue.positions[SYMBOL].contracts
    create = venue.create_order

    async def half_fill(symbol, kind, side, amount, price=None, params=None):
        if (params or {}).get("reduceOnly") and not (
            (params or {}).get("stopLossPrice") or (params or {}).get("takeProfitPrice")
        ):
            amount /= 2
        return await create(symbol, kind, side, amount, price, params)

    venue.create_order = half_fill
    response = await close_part(client, headers, opened["id"], "0.5")
    assert response.status_code == 200, response.text
    remaining = venue.positions[SYMBOL].contracts
    assert remaining == held * D("0.75")
    legs = _open_legs()
    assert legs[0] == ("stop_loss", remaining)
    assert legs[1][1] + legs[2][1] == remaining


# --- venues that answer a new order with its id only (OKX, Bybit) -------------------------
def _id_only(venue_client):
    """The order really fills, but the reply carries no fill size or price, like OKX."""
    create = venue_client.create_order

    async def place(symbol, kind, side, amount, price=None, params=None):
        order = await create(symbol, kind, side, amount, price, params)
        if (params or {}).get("reduceOnly") and kind == "market":
            return {"id": order["id"], "clientOrderId": order.get("clientOrderId")}
        return order

    venue_client.create_order = place


@pytest.mark.parametrize("operation", ["close", "reduce", "flatten"])
async def test_an_id_only_reply_still_closes(operation):
    venue_client, executor = _executor()
    await executor.open_position(_request())
    before = await executor.live_contracts(SYMBOL)
    _id_only(venue_client)
    if operation == "flatten":
        assert await executor.flatten_all() == {"closed": [SYMBOL], "failed": []}
        assert await executor.live_contracts(SYMBOL) == 0
    elif operation == "close":
        closing = await executor.close_market(SYMBOL)
        assert closing is not None and closing.filled == before
        assert closing.average > 0
        assert await executor.live_contracts(SYMBOL) == 0
        assert await venue_client.fetch_open_orders(SYMBOL) == []
    else:
        closing = await executor.reduce(SYMBOL, SignalDirection.LONG, before / 2, "reduce-id")
        assert closing.filled == before / 2 and closing.average > 0
        assert await executor.live_contracts(SYMBOL) == before / 2


async def test_the_exit_price_is_read_from_the_order():
    venue_client, executor = _executor()
    await executor.open_position(_request())
    before = await executor.live_contracts(SYMBOL)
    _id_only(venue_client)
    looked_up = []
    fetch = venue_client.fetch_order

    async def fetch_order(order_id, symbol=None, params=None):
        looked_up.append(order_id)
        order = await fetch(order_id, symbol, params)
        return order | {"average": 1.2345}

    venue_client.fetch_order = fetch_order
    closing = await executor.reduce(SYMBOL, SignalDirection.LONG, before / 2, "reduce-px")
    assert looked_up and closing.average == D("1.2345")


async def test_an_unreadable_order_is_booked_at_the_last_price():
    venue_client, executor = _executor()
    await executor.open_position(_request())
    before = await executor.live_contracts(SYMBOL)
    _id_only(venue_client)

    async def broken(*args, **kwargs):
        raise ExchangeError("order lookup down")

    venue_client.fetch_order = broken
    closing = await executor.reduce(SYMBOL, SignalDirection.LONG, before / 2, "reduce-last")
    assert closing.average == await executor.fetch_last_price(SYMBOL)
    assert await executor.live_contracts(SYMBOL) == before / 2


async def test_a_position_that_updates_late_is_waited_for(monkeypatch):
    from app.trading import cex_executor

    monkeypatch.setattr(cex_executor, "EXIT_SETTLE_DELAY", 0)
    venue_client, executor = _executor()
    await executor.open_position(_request())
    before = await executor.live_contracts(SYMBOL)
    fetch_positions = venue_client.fetch_positions
    stale = {"left": 0}

    async def lagging(symbols=None, params=None):
        rows = await fetch_positions(symbols, params)
        if stale["left"] > 0:
            stale["left"] -= 1
            return [row | {"contracts": float(before)} for row in rows] or [
                {"symbol": SYMBOL, "contracts": float(before)}
            ]
        return rows

    create = venue_client.create_order

    async def place(symbol, kind, side, amount, price=None, params=None):
        order = await create(symbol, kind, side, amount, price, params)
        if (params or {}).get("reduceOnly") and kind == "market":
            stale["left"] = 1  # the next position read still shows the old size
        return order

    venue_client.fetch_positions = lagging
    venue_client.create_order = place
    closing = await executor.reduce(SYMBOL, SignalDirection.LONG, before / 2, "reduce-lag")
    assert closing.filled == before / 2


async def test_booking_never_exceeds_the_request():
    venue_client, executor = _executor()
    await executor.open_position(_request())
    before = await executor.live_contracts(SYMBOL)
    create = venue_client.create_order

    async def overfill(symbol, kind, side, amount, price=None, params=None):
        # The venue took off more than asked (say a stop filled at the same moment).
        if (params or {}).get("reduceOnly") and kind == "market":
            amount = float(before) * 0.75
        return await create(symbol, kind, side, amount, price, params)

    venue_client.create_order = overfill
    closing = await executor.reduce(SYMBOL, SignalDirection.LONG, before / 2, "reduce-cap")
    assert closing.filled == before / 2


async def test_nothing_to_reduce_is_refused_before_ordering():
    venue_client, executor = _executor()
    calls = []

    async def place(*args, **kwargs):
        calls.append(args)
        return {"id": "x"}

    venue_client.create_order = place
    with pytest.raises(RiskViolation, match="no position"):
        await executor.reduce(SYMBOL, SignalDirection.LONG, D(1), "reduce-none")
    assert calls == []
