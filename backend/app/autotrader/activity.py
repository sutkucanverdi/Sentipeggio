"""Why the bot did or did not trade: how many headlines reached each of its gates.

The gates are the ones ``BotService`` applies, in the same order, so a quiet bot can be
told apart from a broken one.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.autotrader.service import MAX_NEWS_AGE_FOR_TRADING, TRADE_DIRECTIONS
from app.models import BotDecision, NewsArticle, RiskProfile, Token
from app.news.analyzer import FALLBACK_MODEL


@dataclass(frozen=True, slots=True)
class BotActivity:
    hours: int
    # Each count is a subset of the one before it.
    collected: int
    read_by_ai: int
    fresh: int
    directional: int
    tradable: int
    above_threshold: int
    decisions: int
    executed: int
    # Strongest reading among the tradable ones, to compare with the threshold.
    best_impact: int | None
    min_impact: int
    last_collected_at: datetime | None
    last_read_at: datetime | None


async def bot_activity(
    session: AsyncSession, profile: RiskProfile, now: datetime, hours: int = 24
) -> BotActivity:
    since = now - timedelta(hours=hours)
    rows = (
        await session.execute(
            select(
                NewsArticle.fetched_at,
                NewsArticle.published_at,
                NewsArticle.analyzed_at,
                NewsArticle.analysis_model,
                NewsArticle.impact,
                NewsArticle.direction,
                NewsArticle.main_coin,
                NewsArticle.coins,
            ).where(NewsArticle.fetched_at >= since)
        )
    ).all()
    markets = {
        symbol.upper()
        for symbol in await session.scalars(
            select(Token.symbol).where(Token.cex_symbol.is_not(None))
        )
    }
    read = [r for r in rows if r.analyzed_at is not None and r.analysis_model != FALLBACK_MODEL]
    fresh = [
        r
        for r in read
        if r.analyzed_at - (r.published_at or r.fetched_at) <= MAX_NEWS_AGE_FOR_TRADING
    ]
    directional = [r for r in fresh if r.direction in TRADE_DIRECTIONS]
    tradable = []
    for row in directional:
        coin = (row.main_coin or "").strip().upper()
        if coin in markets and coin in (row.coins or []):
            tradable.append(row)
    strong = [r for r in tradable if (r.impact or 0) >= profile.min_news_impact]
    statuses = dict(
        (
            await session.execute(
                select(BotDecision.status, func.count())
                .where(BotDecision.user_id == profile.user_id, BotDecision.created_at >= since)
                .group_by(BotDecision.status)
            )
        )
        .tuples()
        .all()
    )
    last_collected = await session.scalar(select(func.max(NewsArticle.fetched_at)))
    last_read = await session.scalar(select(func.max(NewsArticle.analyzed_at)))
    return BotActivity(
        hours=hours,
        collected=len(rows),
        read_by_ai=len(read),
        fresh=len(fresh),
        directional=len(directional),
        tradable=len(tradable),
        above_threshold=len(strong),
        decisions=sum(statuses.values()),
        executed=statuses.get("executed", 0),
        best_impact=max((int(r.impact or 0) for r in tradable), default=None),
        min_impact=int(profile.min_news_impact),
        last_collected_at=last_collected,
        last_read_at=last_read,
    )
