"""Keeps the stored coin prices on the real market price.

In every mode the ``tokens`` table follows the real price, so pages that show the stored
price (Token Röntgeni, risk notes) are current. In mock mode the demo market and the demo
exchange move with it too: the money stays fake and orders stay on the mock exchange, so a
beginner's demo trade behaves like the market they read about. On testnet and live the
orders and stops keep using the venue's own prices.
"""

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import ExecutionMode, get_settings
from app.intelligence.market_data import MarketDataError, MockMarketData
from app.intelligence.public_market import PUBLIC_PAIRS
from app.models import Token
from app.services.runtime import get_market_data, get_public_market
from app.trading.mock_exchange import move_mock_market

logger = logging.getLogger(__name__)


async def sync_real_prices(session: AsyncSession, symbols: list[str] | None = None) -> int:
    """Returns how many coins got a fresh price."""
    public = get_public_market()
    if public is None:
        return 0
    feed = get_market_data()
    demo = get_settings().execution_mode is ExecutionMode.MOCK and isinstance(feed, MockMarketData)
    wanted = [s.upper() for s in symbols] if symbols else list(PUBLIC_PAIRS)
    wanted = [s for s in wanted if s in PUBLIC_PAIRS]
    if not wanted:
        return 0
    tokens = (await session.execute(select(Token).where(Token.symbol.in_(wanted)))).scalars().all()
    moved = 0
    try:
        tickers = await public.tickers()  # one shared, cached request for every coin
    except MarketDataError as exc:
        logger.warning("real prices unavailable: %s", exc)
        tickers = {}
    for token in tokens:
        ticker = tickers.get(token.symbol)
        if ticker is not None:
            price = ticker.price
        else:
            try:
                price = await public.last_price(token.symbol)
            except MarketDataError as exc:
                logger.warning("real price for %s unavailable: %s", token.symbol, exc)
                continue
        if demo:
            feed.set_price(token.symbol, price)  # type: ignore[union-attr]
            if token.cex_symbol:
                move_mock_market(token.cex_symbol, float(price))
        token.price_usd = price
        moved += 1
    if moved:
        await session.commit()
    return moved
