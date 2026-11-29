"""Keeps the demo market on the real price of BTC, ETH and SOL in mock mode.

The money stays fake and orders stay on the mock exchange; only the price is real, so a
beginner's demo trade behaves like the market they read about.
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
    """Returns how many coins were moved. Does nothing outside mock mode."""
    if get_settings().execution_mode is not ExecutionMode.MOCK:
        return 0
    public = get_public_market()
    feed = get_market_data()
    if public is None or not isinstance(feed, MockMarketData):
        return 0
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
        feed.set_price(token.symbol, price)
        if token.cex_symbol:
            move_mock_market(token.cex_symbol, float(price))
        token.price_usd = price
        moved += 1
    if moved:
        await session.commit()
    return moved
