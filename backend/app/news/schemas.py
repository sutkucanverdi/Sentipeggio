"""What the API and the stream send for one article."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.models import NewsArticle
from app.news.analyzer import FALLBACK_MODEL


class NewsOut(BaseModel):
    id: str
    source: str
    title: str
    url: str | None
    summary: str
    published_at: datetime | None
    fetched_at: datetime
    coins: list[str]
    analyzed: bool
    # False when word rules scored it because the model could not be reached. The bot never
    # trades on such a reading, so the panel must not show it as the model's opinion.
    read_by_ai: bool
    impact: int | None
    direction: Literal["long", "short", "neutral"] | None
    main_coin: str | None
    summary_tr: str


class SourceOut(BaseModel):
    name: str
    kind: Literal["rss", "binance", "cryptopanic"]
    enabled: bool
    last_ok_at: datetime | None
    last_error: str | None
    items_24h: int


def news_out(article: NewsArticle) -> NewsOut:
    direction = article.direction if article.direction in {"long", "short", "neutral"} else None
    return NewsOut(
        id=article.id,
        source=article.source,
        title=article.title,
        url=article.url,
        summary=article.summary or "",
        published_at=article.published_at,
        fetched_at=article.fetched_at,
        coins=[str(coin) for coin in (article.coins or [])],
        analyzed=article.analyzed_at is not None,
        read_by_ai=article.analyzed_at is not None
        and article.analysis_model != FALLBACK_MODEL,
        impact=article.impact,
        direction=direction,  # type: ignore[arg-type]
        main_coin=article.main_coin,
        summary_tr=article.summary_tr or "",
    )
