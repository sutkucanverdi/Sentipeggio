"""Coin outlook: real price, seven-day scenarios with and without headlines, track record."""

import logging
from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import CurrentUser, SessionDep
from app.intelligence.market_data import MarketDataError
from app.intelligence.outlook import HORIZON_DAYS, Probabilities
from app.intelligence.public_market import MAJOR_COINS, PUBLIC_PAIRS
from app.models import Token
from app.services.outlook import build_outlook
from app.services.runtime import get_news_feed, get_news_reader, get_public_market

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1")

DISABLED = "Gerçek fiyat verisi kapalı (PUBLIC_MARKET_DATA=false)."
UNAVAILABLE = "Gerçek fiyatlara şu an ulaşılamıyor. Biraz sonra tekrar deneyin."


class CoinCard(BaseModel):
    symbol: str
    name: str
    price: Decimal | None
    change_24h: float | None
    tradable: bool


class Odds(BaseModel):
    up: float
    flat: float
    down: float
    most_likely: str


class Scenario(BaseModel):
    odds: Odds
    low: float
    high: float
    band: float
    similar_days: int
    reasons: list[str]


class Facts(BaseModel):
    price: float
    change_24h: float | None
    change_7d: float | None
    change_30d: float | None
    volatility: str
    weekly_swing: float
    trend: str


class Headline(BaseModel):
    title: str
    link: str | None
    source: str
    published_at: datetime | None


class NewsView(BaseModel):
    available: bool
    score: float
    summary: str
    positives: list[str]
    negatives: list[str]
    model: str
    shift: float
    headlines: list[Headline]


class Replay(BaseModel):
    days: int
    hit_rate: float | None
    baseline_hit_rate: float | None
    brier: float
    baseline_brier: float
    range_rate: float | None


class Track(BaseModel):
    resolved: int
    hits: int
    pending: int


class OutlookOut(BaseModel):
    symbol: str
    name: str
    horizon_days: int
    generated_at: datetime
    source: str
    facts: Facts
    price_only: Scenario
    with_news: Odds
    news: NewsView
    replay: Replay
    track: dict[str, Track]
    tradable: bool


def _odds(probabilities: Probabilities) -> Odds:
    return Odds(
        up=round(probabilities.up, 4),
        flat=round(probabilities.flat, 4),
        down=round(probabilities.down, 4),
        most_likely=probabilities.most_likely,
    )


async def _majors(session: SessionDep) -> dict[str, Token]:
    rows = await session.execute(select(Token).where(Token.symbol.in_(list(PUBLIC_PAIRS))))
    return {token.symbol: token for token in rows.scalars().all()}


@router.get("/outlook", response_model=list[CoinCard])
async def list_coins(session: SessionDep, _user: CurrentUser) -> list[CoinCard]:
    market = get_public_market()
    tokens = await _majors(session)
    cards: list[CoinCard] = []
    for symbol, name, _gecko, _market in MAJOR_COINS:
        token = tokens.get(symbol)
        price: Decimal | None = None
        change: float | None = None
        if market is not None:
            try:
                candles = await market.candles(symbol, "1d", 1000)
                price = candles[-1].close
                if len(candles) >= 2 and candles[-2].close:
                    change = float(candles[-1].close / candles[-2].close) - 1
            except MarketDataError as exc:
                logger.warning("coin card for %s: %s", symbol, exc)
        cards.append(
            CoinCard(
                symbol=symbol,
                name=name,
                price=price,
                change_24h=change,
                tradable=bool(token and token.cex_symbol),
            )
        )
    return cards


@router.get("/outlook/{symbol}", response_model=OutlookOut)
async def coin_outlook(symbol: str, session: SessionDep, _user: CurrentUser) -> OutlookOut:
    symbol = symbol.upper()
    if symbol not in PUBLIC_PAIRS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bu coin için görünüm yok.")
    market = get_public_market()
    if market is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, DISABLED)
    token = (await _majors(session)).get(symbol)
    if token is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bu coin henüz eklenmemiş.")
    try:
        outlook = await build_outlook(session, token, market, get_news_feed(), get_news_reader())
    except MarketDataError as exc:
        logger.warning("outlook for %s: %s", symbol, exc)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, UNAVAILABLE) from exc
    except ValueError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Yeterli fiyat geçmişi yok."
        ) from exc
    parts = outlook.parts
    scenario = parts.scenario
    reading = parts.reading
    return OutlookOut(
        symbol=outlook.symbol,
        name=outlook.name,
        horizon_days=HORIZON_DAYS,
        generated_at=parts.generated_at,
        source="Binance / OKX herkese açık fiyatları",
        facts=Facts(
            price=parts.facts.price,
            change_24h=parts.facts.change_24h,
            change_7d=parts.facts.change_7d,
            change_30d=parts.facts.change_30d,
            volatility=parts.facts.volatility,
            weekly_swing=parts.facts.weekly_swing,
            trend=parts.facts.trend,
        ),
        price_only=Scenario(
            odds=_odds(scenario.probabilities),
            low=scenario.low,
            high=scenario.high,
            band=scenario.band,
            similar_days=scenario.similar_days,
            reasons=scenario.reasons,
        ),
        with_news=_odds(parts.with_news),
        news=NewsView(
            available=not parts.news_error,
            score=reading.score,
            summary=reading.summary,
            positives=reading.positives,
            negatives=reading.negatives,
            model=reading.model,
            shift=round(parts.news_shift, 4),
            headlines=[
                Headline(
                    title=item.title,
                    link=item.link,
                    source=item.source,
                    published_at=item.published_at,
                )
                for item in parts.news
            ],
        ),
        replay=Replay(
            days=parts.backtest.days,
            hit_rate=parts.backtest.hit_rate,
            baseline_hit_rate=parts.backtest.baseline_hit_rate,
            brier=round(parts.backtest.brier, 4),
            baseline_brier=round(parts.backtest.baseline_brier, 4),
            range_rate=parts.backtest.range_rate,
        ),
        track={
            variant: Track(resolved=r.resolved, hits=r.hits, pending=r.pending)
            for variant, r in outlook.track.items()
        },
        tradable=bool(token.cex_symbol),
    )
