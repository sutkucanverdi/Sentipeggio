"""Price alerts: checked on every worker tick against the real public price."""

import logging
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.intelligence.market_data import MarketDataError
from app.intelligence.public_market import PublicMarketData
from app.models import PriceAlert
from app.services.notifications import Notifier
from app.services.trade_texts import tr_number

logger = logging.getLogger(__name__)

MAX_ACTIVE_ALERTS = 20


def tr_price(value: Decimal) -> str:
    """59078.5 -> "$59.078,50", 0.05514 -> "$0,05514"."""
    number = float(value)
    if abs(number) >= 1:
        text = f"{number:,.2f}"
    else:
        text = f"{number:.6f}".rstrip("0")
        text = text + "0" if text.endswith(".") else text
    return "$" + tr_number(text)


def alert_message(alert: PriceAlert, price: Decimal) -> str:
    side = "üstüne çıktı" if alert.direction == "above" else "altına indi"
    text = f"{alert.symbol} {tr_price(alert.price)} {side}. Şu anki fiyat: {tr_price(price)}."
    if alert.note:
        text += f" Notunuz: {alert.note}"
    return text


def crossed(alert: PriceAlert, price: Decimal) -> bool:
    return price >= alert.price if alert.direction == "above" else price <= alert.price


async def check_price_alerts(
    session: AsyncSession,
    market: PublicMarketData,
    notifier: Notifier,
    now: datetime | None = None,
) -> int:
    """Fires every active alert whose price has been crossed. Returns how many fired."""
    alerts = (
        (await session.execute(select(PriceAlert).where(PriceAlert.is_active.is_(True))))
        .scalars()
        .all()
    )
    if not alerts:
        return 0
    try:
        tickers = await market.tickers()
    except MarketDataError as exc:
        logger.warning("price alerts skipped: %s", exc)
        return 0
    now = now or datetime.now(UTC)
    fired: list[tuple[PriceAlert, Decimal]] = []
    for alert in alerts:
        ticker = tickers.get(alert.symbol)
        if ticker is None or not crossed(alert, ticker.price):
            continue
        # Switched off before anything is sent, so a slow channel cannot fire it twice.
        alert.is_active = False
        alert.triggered_at = now
        alert.triggered_price = ticker.price
        fired.append((alert, ticker.price))
    if not fired:
        return 0
    await session.commit()
    for alert, price in fired:
        try:
            alert.delivered = await notifier.notify_user(
                session,
                alert.user_id,
                "price_alert",
                alert_message(alert, price),
                {"symbol": alert.symbol, "direction": alert.direction, "price": str(price)},
            )
        except Exception:
            logger.exception("price alert %s could not be delivered", alert.id)
            alert.delivered = 0
    await session.commit()
    return len(fired)
