"""A restarted demo exchange forgets its trades; the panel must not show them open forever."""

from decimal import Decimal as D

from sqlalchemy import select

from app.core.config import ExecutionMode
from app.models import AuditLog, Position, TradeOrder
from app.models.enums import OrderStatus, PositionStatus
from app.services.runtime import build_orchestrator
from app.trading.mock_exchange import reset_mock_exchanges
from tests.test_phase5_platform import (  # noqa: F401
    clean_runtime,
    client,
    positions,
    set_price,
    tokens,
    trader,
)
from tests.test_phase9_manual_trading import manual


async def _open_then_restart(http) -> tuple[dict, dict]:
    headers = await trader(http)
    opened = (await manual(http, headers)).json()
    assert opened["status"] == "filled", opened
    # What a server restart does to the in-memory demo exchange.
    reset_mock_exchanges()
    return headers, opened["position"]


class TestForgottenDemoTrades:
    async def test_closed_at_the_demo_price_with_a_clear_reason(self, client, tokens, session):  # noqa: F811
        headers, opened = await _open_then_restart(client)
        await set_price(client, headers, "ARB", "1.10")  # also runs position management
        [row] = await positions(client, headers)
        assert row["status"] == "closed" and row["close_reason"] == "demo_reset"
        assert D(row["remaining_amount"]) == 0
        # A long from about 1.00 closed at 1.10 books a gain, net of fees.
        assert D(row["realized_pnl_usd"]) > 0
        orders = (
            (
                await session.execute(
                    select(TradeOrder).where(TradeOrder.position_id == opened["id"])
                )
            )
            .scalars()
            .all()
        )
        assert all(o.status is not OrderStatus.OPEN for o in orders)
        audit = await session.scalar(
            select(AuditLog).where(AuditLog.action == "demo_position_reset")
        )
        assert audit is not None and audit.detail["position_id"] == opened["id"]

    async def test_a_live_demo_trade_is_left_alone(self, client, tokens):  # noqa: F811
        headers = await trader(client)
        assert (await manual(client, headers)).json()["status"] == "filled"
        await set_price(client, headers, "ARB", "1.01")
        [row] = await positions(client, headers)
        assert row["status"] == "open"

    async def test_testnet_never_closes_on_a_missing_order(
        self,
        client,  # noqa: F811
        tokens,  # noqa: F811
        session,
        monkeypatch,
    ):
        await _open_then_restart(client)
        orchestrator = build_orchestrator(session)
        testnet = orchestrator.settings.model_copy(update={"execution_mode": ExecutionMode.TESTNET})
        monkeypatch.setattr(orchestrator, "settings", testnet)
        # The venue may simply lag: the error is logged and the trade stays open.
        assert await orchestrator.manage_open_positions() == 0
        position = await session.scalar(select(Position))
        await session.refresh(position)
        assert position.status is PositionStatus.OPEN
