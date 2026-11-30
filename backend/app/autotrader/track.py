"""How often the news bot's headlines were right, measured on the real price afterwards.

Every analysed headline that passed the bot's own rules is recorded with the real price
at the moment the bot could have acted and 1, 4 and 24 hours later. A hit is a headline
whose direction made money after a round trip of trading fees. The report sets this
against two plain baselines: a coin flip (fewer than half profitable once fees are paid)
and "always buy" on the same moments. A result only counts as better than chance when the
95% interval of the hit rate stays above one half and the average return beats both zero
and "always buy".

Stops, take-profits and leverage are left out: these are plain price moves. A 3x position
would have moved three times as much, both ways.
"""

import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.autotrader.service import MAX_NEWS_AGE_FOR_TRADING
from app.intelligence.market_data import Candle, MarketDataError
from app.intelligence.public_market import PUBLIC_PAIRS
from app.models import BotDecision, NewsArticle, NewsOutcome
from app.news.analyzer import FALLBACK_MODEL as KEYWORD_RULES_MODEL

logger = logging.getLogger(__name__)

# Lower than the default trading threshold (70), so the record also covers users who
# set a lower one and there is enough data to say something early on.
RECORD_MIN_IMPACT = 50
HORIZONS: dict[str, timedelta] = {
    "1h": timedelta(hours=1),
    "4h": timedelta(hours=4),
    "24h": timedelta(hours=24),
}
CANDLE_TIMEFRAME = "15m"
CANDLE_STEP = timedelta(minutes=15)
CANDLE_LIMIT = 1000  # about ten days of 15-minute candles
# Past this, the prices are outside the candle window and the row is given up.
GIVE_UP_AFTER = timedelta(days=9)
LOOKBACK = timedelta(days=9)
MIN_RESULTS = 20
RECENT_LIMIT = 20
TRADED = ("executed", "approved")


class CandleSource(Protocol):
    async def candles(self, symbol: str, timeframe: str, limit: int) -> list[Candle]: ...


# --- recording --------------------------------------------------------------------------
async def record_new(session: AsyncSession, now: datetime) -> int:
    """Adds a row for each eligible headline that has none yet; returns how many."""
    recorded = select(NewsOutcome.article_id).where(NewsOutcome.article_id.is_not(None))
    rows = await session.scalars(
        select(NewsArticle)
        .where(
            NewsArticle.analyzed_at.is_not(None),
            NewsArticle.analyzed_at >= now - LOOKBACK,
            NewsArticle.direction.in_(("long", "short")),
            NewsArticle.impact >= RECORD_MIN_IMPACT,
            NewsArticle.main_coin.in_(list(PUBLIC_PAIRS)),
            NewsArticle.analysis_model != KEYWORD_RULES_MODEL,
            NewsArticle.analysis_model != "",
            NewsArticle.id.not_in(recorded),
        )
        .order_by(NewsArticle.analyzed_at)
        .limit(500)
    )
    added = 0
    for article in rows.all():
        when = article.published_at or article.fetched_at
        # The bot ignores news that was already old when it was read; so does the record.
        if article.analyzed_at - when > MAX_NEWS_AGE_FOR_TRADING:  # type: ignore[operator]
            continue
        # Nor does it trade a coin the article is not tagged with (a misread main coin).
        if (article.main_coin or "").strip().upper() not in (article.coins or []):
            continue
        session.add(
            NewsOutcome(
                article_id=article.id,
                symbol=(article.main_coin or "").upper(),
                direction=article.direction or "long",
                impact=int(article.impact or 0),
                title=article.title[:300],
                source=article.source[:80],
                entry_at=article.analyzed_at,
                status="open",
            )
        )
        added += 1
    if added:
        await session.commit()
    return added


def price_from(candles: Sequence[Candle], when: datetime) -> Decimal | None:
    """Opening price of the first candle that starts at or after ``when``.

    Using the next candle's open, never one that started before ``when``, keeps any
    price the bot could not have known out of the result.
    """
    for candle in candles:
        if candle.time >= when:
            return candle.open
    return None


async def resolve_open(session: AsyncSession, market: CandleSource, now: datetime) -> int:
    """Fills in the prices that are known by now; returns how many rows changed."""
    rows = (
        await session.scalars(
            select(NewsOutcome).where(NewsOutcome.status == "open").order_by(NewsOutcome.entry_at)
        )
    ).all()
    by_symbol: dict[str, list[NewsOutcome]] = {}
    for row in rows:
        by_symbol.setdefault(row.symbol, []).append(row)
    changed = 0
    for symbol, group in by_symbol.items():
        try:
            candles = await market.candles(symbol, CANDLE_TIMEFRAME, CANDLE_LIMIT)
        except MarketDataError as exc:
            logger.info("news outcomes: no candles for %s: %s", symbol, exc)
            candles = []
        first = candles[0].time if candles else None
        for row in group:
            before = (row.entry_price, row.price_1h, row.price_4h, row.price_24h, row.status)
            if first is not None and row.entry_at >= first - CANDLE_STEP:
                if row.entry_price is None:
                    row.entry_price = price_from(candles, row.entry_at)
                if row.entry_price is not None:
                    for name, delta in HORIZONS.items():
                        column = f"price_{name}"
                        if getattr(row, column) is None and row.entry_at + delta <= now:
                            setattr(row, column, price_from(candles, row.entry_at + delta))
            if row.entry_price is not None and None not in (
                row.price_1h,
                row.price_4h,
                row.price_24h,
            ):
                row.status = "done"
                row.resolved_at = now
            elif now - row.entry_at > GIVE_UP_AFTER:
                row.status = "expired"
                row.resolved_at = now
            if (row.entry_price, row.price_1h, row.price_4h, row.price_24h, row.status) != before:
                changed += 1
    if changed:
        await session.commit()
    return changed


async def update_outcomes(session: AsyncSession, market: CandleSource, now: datetime) -> int:
    added = await record_new(session, now)
    return added + await resolve_open(session, market, now)


# --- the report -------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Stats:
    count: int
    hits: int
    hit_rate: float | None
    hit_low: float | None  # 95% Wilson interval
    hit_high: float | None
    avg_return: float | None  # after fees, as a ratio
    always_long_return: float | None  # "always buy" on the same moments, after fees


@dataclass(frozen=True, slots=True)
class Group:
    key: str
    label: str
    horizons: dict[str, Stats]


@dataclass(frozen=True, slots=True)
class RecentOutcome:
    symbol: str
    direction: str
    impact: int
    title: str
    source: str
    entry_at: datetime
    entry_price: Decimal | None
    moves: dict[str, float | None]  # price move in the headline's direction, before fees


@dataclass(frozen=True, slots=True)
class TrackReport:
    min_impact: int
    fee_round_trip: float
    verdict: str
    verdict_level: str  # "waiting", "no_edge", "edge"
    groups: list[Group]
    recent: list[RecentOutcome] = field(default_factory=list)
    recorded: int = 0
    pending: int = 0


def wilson(hits: int, count: int, z: float = 1.96) -> tuple[float, float]:
    """95% interval for a hit rate; honest with small samples."""
    if count == 0:
        return (0.0, 1.0)
    rate = hits / count
    denominator = 1 + z * z / count
    centre = (rate + z * z / (2 * count)) / denominator
    spread = z * math.sqrt(rate * (1 - rate) / count + z * z / (4 * count * count)) / denominator
    return (max(0.0, centre - spread), min(1.0, centre + spread))


def move(row: NewsOutcome, horizon: str, direction: str | None = None) -> float | None:
    """The price move in ``direction`` (the headline's by default), before fees."""
    after = getattr(row, f"price_{horizon}")
    if row.entry_price is None or after is None or not row.entry_price:
        return None
    change = float(after / row.entry_price) - 1
    return change if (direction or row.direction) == "long" else -change


def stats(pairs: Sequence[tuple[NewsOutcome, str]], horizon: str, fee: float) -> Stats:
    """``pairs``: (outcome, direction taken)."""
    moves: list[float] = []
    longs: list[float] = []
    for row, direction in pairs:
        taken = move(row, horizon, direction)
        if taken is None:
            continue
        moves.append(taken)
        longs.append(move(row, horizon, "long") or 0.0)
    count = len(moves)
    if count == 0:
        return Stats(0, 0, None, None, None, None, None)
    # A hit is a trade that made money after fees, not merely the right direction.
    hits = sum(1 for value in moves if value - fee > 0)
    low, high = wilson(hits, count)
    return Stats(
        count=count,
        hits=hits,
        hit_rate=hits / count,
        hit_low=low,
        hit_high=high,
        avg_return=sum(moves) / count - fee,
        always_long_return=sum(longs) / count - fee,
    )


def _pct(value: float) -> str:
    return f"%{abs(value) * 100:.1f}".replace(".", ",")


def verdict(main: Stats, min_impact: int) -> tuple[str, str]:
    """A plain-Turkish reading of the 4-hour result for the user's own threshold."""
    if main.count < MIN_RESULTS:
        return (
            "waiting",
            f"Henüz yeterli sonuç yok: etkisi {min_impact} ve üstü olan {main.count} haberin "
            f"4 saatlik sonucu belli. Güvenilir bir yorum için en az {MIN_RESULTS} gerekir; "
            "bot çalıştıkça sonuçlar birikir.",
        )
    assert main.hit_rate is not None and main.hit_low is not None
    assert main.avg_return is not None and main.always_long_return is not None
    rate = _pct(main.hit_rate)
    gain = "kazanç" if main.avg_return >= 0 else "zarar"
    result = (
        f"4 saat sonunda {main.count} haberin {rate} kadarı ücretler düşüldükten sonra kârlı "
        f"çıktı; işlem başına ortalama {_pct(main.avg_return)} {gain}."
    )
    if main.hit_low > 0.5 and main.avg_return > max(0.0, main.always_long_return):
        return (
            "edge",
            f"{result} Bu, şanstan ve aynı anlarda hep alım yapmaktan belirgin şekilde iyi. "
            "Geçmişteki sonuç geleceği garanti etmez.",
        )
    return (
        "no_edge",
        f"{result} Bu, şanstan belirgin şekilde iyi değil. Gerçek paraya geçmeden önce "
        "testnette izlemeye devam edin.",
    )


async def track_report(
    session: AsyncSession, user_id: str, min_impact: int, fee_rate: Decimal
) -> TrackReport:
    fee = float(fee_rate) * 2  # in and out
    rows = (
        await session.scalars(
            select(NewsOutcome)
            .where(NewsOutcome.entry_price.is_not(None))
            .order_by(NewsOutcome.entry_at.desc())
        )
    ).all()
    decisions = (
        await session.execute(
            select(BotDecision.article_id, BotDecision.status, BotDecision.direction).where(
                BotDecision.user_id == user_id, BotDecision.article_id.is_not(None)
            )
        )
    ).all()
    by_article = {row.article_id: row for row in rows if row.article_id}
    traded: list[tuple[NewsOutcome, str]] = []
    skipped: list[tuple[NewsOutcome, str]] = []
    for article_id, status, direction in decisions:
        row = by_article.get(article_id)
        if row is None:
            continue
        if status in TRADED and direction in ("long", "short"):
            traded.append((row, direction))
        elif status == "skipped":
            skipped.append((row, row.direction))  # what following the headline would have done

    own = [(row, row.direction) for row in rows if row.impact >= min_impact]
    every = [(row, row.direction) for row in rows]
    groups = [
        Group("threshold", f"Etkisi {min_impact} ve üstü haberler", {}),
        Group("all", f"Yönü belli tüm haberler (etki {RECORD_MIN_IMPACT}+)", {}),
        Group("traded", "Botun açtığı işlemler", {}),
        Group("skipped", "Botun pas geçtiği haberler", {}),
    ]
    sources = {"threshold": own, "all": every, "traded": traded, "skipped": skipped}
    for group in groups:
        for horizon in HORIZONS:
            group.horizons[horizon] = stats(sources[group.key], horizon, fee)

    level, text = verdict(groups[0].horizons["4h"], min_impact)
    recorded = await session.scalar(select(func.count()).select_from(NewsOutcome)) or 0
    pending = (
        await session.scalar(
            select(func.count()).select_from(NewsOutcome).where(NewsOutcome.status == "open")
        )
        or 0
    )
    recent = [
        RecentOutcome(
            symbol=row.symbol,
            direction=row.direction,
            impact=row.impact,
            title=row.title,
            source=row.source,
            entry_at=row.entry_at,
            entry_price=row.entry_price,
            moves={horizon: move(row, horizon) for horizon in HORIZONS},
        )
        for row in rows[:RECENT_LIMIT]
    ]
    return TrackReport(
        min_impact=min_impact,
        fee_round_trip=fee,
        verdict=text,
        verdict_level=level,
        groups=groups,
        recent=recent,
        recorded=int(recorded),
        pending=int(pending),
    )
