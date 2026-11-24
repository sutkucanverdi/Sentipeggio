"""Builds the coin outlook page: real prices, scenarios, headlines and a track record."""

import asyncio
import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.coins import COINS
from app.intelligence.market_data import Candle
from app.intelligence.news import NewsFeed, NewsItem
from app.intelligence.outlook import (
    HORIZON_DAYS,
    BacktestResult,
    LexiconNewsReader,
    MarketFacts,
    NewsReader,
    NewsReaderUnavailable,
    NewsReading,
    PriceScenario,
    Probabilities,
    apply_news,
    backtest,
    classify,
    closed_closes,
    market_facts,
    price_scenario,
)
from app.intelligence.public_market import PublicMarketData
from app.models import Forecast, Token

logger = logging.getLogger(__name__)

TRACK_WINDOW = 30
CACHE_SECONDS = 300


@dataclass(frozen=True, slots=True)
class TrackRecord:
    resolved: int
    hits: int
    pending: int


@dataclass(frozen=True, slots=True)
class OutlookParts:
    """Everything that does not depend on the database; cached per coin."""

    facts: MarketFacts
    scenario: PriceScenario
    backtest: BacktestResult
    news: list[NewsItem]
    news_error: bool
    reading: NewsReading
    with_news: Probabilities
    news_shift: float
    candles: list[Candle]
    generated_at: datetime


@dataclass(frozen=True, slots=True)
class Outlook:
    symbol: str
    name: str
    parts: OutlookParts
    track: dict[str, TrackRecord]


_cache: dict[str, tuple[float, OutlookParts]] = {}


def clear_outlook_cache() -> None:
    _cache.clear()


async def ensure_major_coins(session: AsyncSession) -> int:
    """Adds the real-price coins as tradable tokens if they are missing."""
    existing = set((await session.execute(select(Token.symbol))).scalars().all())
    added = 0
    for coin in COINS:
        if coin.symbol in existing:
            continue
        session.add(
            Token(
                symbol=coin.symbol,
                name=coin.name,
                chain=coin.coingecko_id,
                coingecko_id=coin.coingecko_id,
                cex_symbol=coin.market,
                price_usd=coin.placeholder,
                # No Snapshot space or unlock slug: the event detectors skip them and
                # they are followed through prices and headlines instead.
            )
        )
        added += 1
    if added:
        await session.commit()
    return added


async def _read_news(
    symbol: str, feed: NewsFeed | None, reader: NewsReader
) -> tuple[list[NewsItem], bool, NewsReading]:
    items: list[NewsItem] = []
    error = feed is None
    if feed is not None:
        try:
            items = await feed.latest(symbol)
            error = not items and bool(feed.last_errors)
        except Exception:
            logger.exception("news feed failed for %s", symbol)
            error = True
    try:
        reading = await reader.read(symbol, items)
    except NewsReaderUnavailable as exc:
        logger.warning("news reader unavailable (%s); using word counts", exc)
        reading = await LexiconNewsReader().read(symbol, items)
    return items, error, reading


async def build_parts(
    symbol: str,
    market: PublicMarketData,
    feed: NewsFeed | None,
    reader: NewsReader,
    now: datetime,
) -> OutlookParts:
    candles = await market.candles(symbol, "1d", 1000)
    closes, price = closed_closes(candles)
    facts = market_facts(closes, price)
    scenario = price_scenario(closes, price)
    # The replay walks a year of days; keep it off the event loop.
    result = await asyncio.to_thread(backtest, [*closes, price])
    items, news_error, reading = await _read_news(symbol, feed, reader)
    with_news, shift = apply_news(scenario.probabilities, reading.score, len(items))
    return OutlookParts(
        facts=facts,
        scenario=scenario,
        backtest=result,
        news=items,
        news_error=news_error,
        reading=reading,
        with_news=with_news,
        news_shift=shift,
        candles=candles,
        generated_at=now,
    )


def _money(value: float) -> Decimal:
    return Decimal(str(round(value, 8)))


async def record_forecasts(
    session: AsyncSession, symbol: str, parts: OutlookParts, now: datetime
) -> None:
    """One call per coin, variant and UTC day; later views that day reuse it."""
    made_on = now.date().isoformat()
    existing = set(
        (
            await session.execute(
                select(Forecast.variant).where(
                    Forecast.symbol == symbol, Forecast.made_on == made_on
                )
            )
        ).scalars()
    )
    for variant, probabilities in (
        ("price", parts.scenario.probabilities),
        ("news", parts.with_news),
    ):
        if variant in existing:
            continue
        session.add(
            Forecast(
                symbol=symbol,
                variant=variant,
                made_on=made_on,
                horizon_days=HORIZON_DAYS,
                price_at=_money(parts.facts.price),
                band_pct=_money(parts.scenario.band),
                p_up=_money(probabilities.up),
                p_flat=_money(probabilities.flat),
                p_down=_money(probabilities.down),
                predicted=probabilities.most_likely,
                due_at=now + timedelta(days=HORIZON_DAYS),
            )
        )
    try:
        await session.commit()
    except IntegrityError:
        # Another request recorded the same day first.
        await session.rollback()


def price_near(candles: list[Candle], when: datetime, step: timedelta) -> Decimal | None:
    """Opening price of the candle that contains ``when``."""
    for candle in candles:
        if candle.time <= when < candle.time + step:
            return candle.open
    return None


async def resolve_due(
    session: AsyncSession, symbol: str, market: PublicMarketData, now: datetime
) -> int:
    due = (
        (
            await session.execute(
                select(Forecast).where(
                    Forecast.symbol == symbol,
                    Forecast.outcome.is_(None),
                    Forecast.due_at <= now,
                )
            )
        )
        .scalars()
        .all()
    )
    if not due:
        return 0
    hourly = await market.candles(symbol, "1h", 1000)
    daily = await market.candles(symbol, "1d", 1000)
    resolved = 0
    for forecast in due:
        after = price_near(hourly, forecast.due_at, timedelta(hours=1)) or price_near(
            daily, forecast.due_at, timedelta(days=1)
        )
        if after is None or not forecast.price_at:
            continue
        move = float(after / forecast.price_at) - 1
        forecast.price_after = after
        forecast.outcome = classify(move, float(forecast.band_pct))
        forecast.resolved_at = now
        resolved += 1
    await session.commit()
    return resolved


async def track_record(session: AsyncSession, symbol: str) -> dict[str, TrackRecord]:
    records: dict[str, TrackRecord] = {}
    for variant in ("price", "news"):
        resolved = (
            (
                await session.execute(
                    select(Forecast)
                    .where(
                        Forecast.symbol == symbol,
                        Forecast.variant == variant,
                        Forecast.outcome.is_not(None),
                    )
                    .order_by(Forecast.due_at.desc())
                    .limit(TRACK_WINDOW)
                )
            )
            .scalars()
            .all()
        )
        pending = (
            (
                await session.execute(
                    select(Forecast.id).where(
                        Forecast.symbol == symbol,
                        Forecast.variant == variant,
                        Forecast.outcome.is_(None),
                    )
                )
            )
            .scalars()
            .all()
        )
        records[variant] = TrackRecord(
            resolved=len(resolved),
            hits=sum(f.predicted == f.outcome for f in resolved),
            pending=len(pending),
        )
    return records


async def build_outlook(
    session: AsyncSession,
    token: Token,
    market: PublicMarketData,
    feed: NewsFeed | None,
    reader: NewsReader,
    now: datetime | None = None,
    clock=time.monotonic,  # noqa: ANN001
) -> Outlook:
    now = now or datetime.now(UTC)
    symbol = token.symbol.upper()
    cached = _cache.get(symbol)
    if cached is not None and clock() - cached[0] < CACHE_SECONDS:
        parts = cached[1]
    else:
        parts = await build_parts(symbol, market, feed, reader, now)
        _cache[symbol] = (clock(), parts)
    await record_forecasts(session, symbol, parts, now)
    try:
        await resolve_due(session, symbol, market, now)
    except Exception:
        # A missing candle must not take the page down; the call stays pending.
        logger.exception("could not resolve forecasts for %s", symbol)
        await session.rollback()
    return Outlook(symbol, token.name, parts, await track_record(session, symbol))


async def record_daily_forecasts(
    session: AsyncSession,
    market: PublicMarketData,
    feed: NewsFeed | None,
    reader: NewsReader,
    now: datetime | None = None,
) -> int:
    """Records today's call for every coin, so the track record has no gaps on days
    nobody opens the page. Also settles calls that have come due."""
    now = now or datetime.now(UTC)
    today = now.date().isoformat()
    done = set(
        (
            await session.execute(
                select(Forecast.symbol).where(
                    Forecast.made_on == today, Forecast.variant == "price"
                )
            )
        ).scalars()
    )
    symbols = [coin.symbol for coin in COINS if coin.symbol not in done]
    recorded = 0
    for symbol in symbols:
        # Looked up per coin: a rollback after a failure expires everything loaded before.
        token = await session.scalar(select(Token).where(Token.symbol == symbol).limit(1))
        if token is None:
            continue
        try:
            await build_outlook(session, token, market, feed, reader, now=now)
            recorded += 1
        except Exception:
            # One coin without data must not stop the others.
            logger.exception("daily forecast for %s failed", symbol)
            await session.rollback()
    return recorded
