"""Server-sent events for news: a frame whenever an article is stored or its analysis lands.

Like the signal stream, it polls the database, so it also sees rows written by other
worker processes. Storing and analysing both bump ``updated_at``. The query looks a few
seconds behind the cursor so a row committed slightly late is not missed; rows already
sent with the same ``updated_at`` are skipped.
"""

import asyncio
import time
from collections.abc import AsyncIterator, Callable
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import NewsArticle
from app.news.schemas import news_out

PING = ": ping\n\n"
LOOKBACK = timedelta(seconds=10)
MAX_ROWS = 1000


def frame(article: NewsArticle) -> str:
    return f"event: news\ndata: {news_out(article).model_dump_json()}\n\n"


async def news_updates(
    factory: async_sessionmaker[AsyncSession],
    since: datetime,
    interval: float = 3.0,
    ping_every: float = 15.0,
    max_cycles: int | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> AsyncIterator[str]:
    cursor = since
    # A first byte right away, so proxies pass the headers and the client shows "live".
    yield ": connected\n\n"
    # id -> (updated_at, analysed): what was last sent for each recent article.
    sent: dict[str, tuple[datetime, bool]] = {}
    last_frame = clock()
    cycles = 0
    while max_cycles is None or cycles < max_cycles:
        floor = max(since, cursor - LOOKBACK)
        async with factory() as session:
            rows = await session.scalars(
                select(NewsArticle)
                .where(NewsArticle.updated_at > floor)
                .order_by(NewsArticle.updated_at, NewsArticle.id)
                .limit(MAX_ROWS)
            )
            changed = rows.all()
        emitted = False
        for article in changed:
            version = (article.updated_at, article.analyzed_at is not None)
            if sent.get(article.id) == version:
                continue
            sent[article.id] = version
            cursor = max(cursor, article.updated_at)
            emitted = True
            yield frame(article)
        horizon = cursor - LOOKBACK
        for article_id in [key for key, (stamp, _) in sent.items() if stamp <= horizon]:
            del sent[article_id]
        now = clock()
        if emitted:
            last_frame = now
        elif now - last_frame >= ping_every:
            last_frame = now
            yield PING
        cycles += 1
        await asyncio.sleep(interval)
