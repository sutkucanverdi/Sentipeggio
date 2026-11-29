"""Live crypto news: the stored list, a live stream and the health of every source."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import String, cast, func, or_, select

from app.api.deps import CurrentUser, SessionDep
from app.db.base import utcnow
from app.db.session import get_session_factory
from app.models import NewsArticle
from app.news.jobs import get_registry
from app.news.schemas import NewsOut, SourceOut, news_out
from app.news.stream import news_updates

router = APIRouter(prefix="/api/v1")

COIN_PATTERN = r"^[A-Za-z0-9]{1,15}$"


@router.get("/news", response_model=list[NewsOut])
async def list_news(
    session: SessionDep,
    _user: CurrentUser,
    coin: Annotated[str | None, Query(pattern=COIN_PATTERN)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    min_impact: Annotated[int, Query(ge=0, le=100)] = 0,
    before: datetime | None = None,
) -> list[NewsOut]:
    """Newest first, by publication time (fetch time when a source gives none)."""
    when = func.coalesce(NewsArticle.published_at, NewsArticle.fetched_at)
    statement = select(NewsArticle).order_by(when.desc(), NewsArticle.id.desc()).limit(limit)
    if coin:
        symbol = coin.upper()
        # coins is a JSON list; its text form holds "BTC" with quotes on SQLite and
        # PostgreSQL alike. The symbol is alphanumeric, so it cannot carry a wildcard.
        statement = statement.where(
            or_(
                NewsArticle.main_coin == symbol,
                cast(NewsArticle.coins, String).like(f'%"{symbol}"%'),
            )
        )
    if min_impact > 0:
        statement = statement.where(NewsArticle.impact >= min_impact)
    if before is not None:
        if before.tzinfo is None:
            before = before.replace(tzinfo=UTC)
        statement = statement.where(when < before)
    rows = await session.scalars(statement)
    return [news_out(article) for article in rows.all()]


@router.get("/news/stream")
async def stream_news(_user: CurrentUser) -> StreamingResponse:
    return StreamingResponse(
        news_updates(get_session_factory(), utcnow()),
        media_type="text/event-stream",
        headers={"cache-control": "no-store", "x-accel-buffering": "no"},
    )


@router.get("/news/sources", response_model=list[SourceOut])
async def news_sources(_user: CurrentUser) -> list[SourceOut]:
    return [SourceOut(**entry) for entry in get_registry().describe()]
