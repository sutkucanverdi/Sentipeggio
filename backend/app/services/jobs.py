"""Background jobs shared by the inline worker and Celery tasks."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.autotrader.jobs import (
    daily_reports,
    expire_approvals,
    run_autotrader,
    update_news_outcomes,
)
from app.core.config import ExecutionMode, Settings, get_settings, quiet_http_client_logs
from app.intelligence.detectors import RawEvent
from app.intelligence.sources import DefiLlamaUnlockSource, SnapshotSource
from app.models import Token
from app.news.jobs import analyze_pending, poll_news
from app.services.alerts import check_price_alerts
from app.services.outlook import record_daily_forecasts
from app.services.price_sync import sync_real_prices
from app.services.runtime import (
    build_orchestrator,
    build_trading_pipeline,
    get_market_data,
    get_news_feed,
    get_news_reader,
    get_notifier,
    get_public_market,
)

logger = logging.getLogger(__name__)

# Celery workers never run the API's startup, so the loggers are pinned on import as well.
quiet_http_client_logs()


@dataclass(frozen=True, slots=True)
class TickResult:
    confirmed: int
    managed: int


async def run_tick(factory: async_sessionmaker[AsyncSession]) -> TickResult:
    # Mock mode only: demo BTC/ETH/SOL follow the real price before stops are checked.
    async with factory() as session:
        try:
            await sync_real_prices(session)
        except Exception:
            logger.exception("real price sync failed")
    public = get_public_market()
    if public is not None:
        async with factory() as session:
            try:
                await check_price_alerts(session, public, get_notifier())
            except Exception:
                logger.exception("price alert check failed")
    async with factory() as session:
        confirmed = await build_trading_pipeline(session).recheck_pending()
    async with factory() as session:
        # Before managing positions, so a limit entry that just filled is bracketed first.
        await build_orchestrator(session).settle_pending_entries()
    async with factory() as session:
        managed = await build_orchestrator(session).manage_open_positions()
    return TickResult(len(confirmed), managed)


async def poll_sources(factory: async_sessionmaker[AsyncSession], settings: Settings) -> int:
    """Pull public data and feed it to the pipeline. A failing source is skipped."""
    snapshot = SnapshotSource(settings.snapshot_graphql_url)
    unlocks = DefiLlamaUnlockSource(settings.defillama_base_url, settings.defillama_api_key)
    processed = 0
    try:
        async with factory() as session:
            tokens = (
                await session.execute(select(Token).where(Token.is_tracked.is_(True)))
            ).scalars().all()
            pipeline = build_trading_pipeline(session)
            for token in tokens:
                events: list[RawEvent] = []
                try:
                    if token.snapshot_space:
                        events += await snapshot.fetch(token.symbol, token.snapshot_space)
                    if token.defillama_slug:
                        price = (await get_market_data().snapshot(token)).price
                        events += await unlocks.fetch(
                            token.symbol,
                            token.defillama_slug,
                            Decimal(price),
                            market_cap_usd=token.market_cap_usd,
                        )
                except Exception:
                    logger.exception("source polling failed for %s", token.symbol)
                    continue
                for event in events:
                    if await pipeline.process(event) is not None:
                        processed += 1
    finally:
        await snapshot.aclose()
        await unlocks.aclose()
    return processed


FORECAST_CHECK_SECONDS = 3600
BOT_INTERVAL_SECONDS = 60
REPORT_CHECK_SECONDS = 1800
OUTCOME_CHECK_SECONDS = 900


async def _guarded(name: str, job: Callable[[], Awaitable[object]]) -> None:
    try:
        await job()
    except Exception:
        logger.exception("%s failed", name)


async def news_and_bot(factory: async_sessionmaker[AsyncSession]) -> None:
    """Fresh headlines, their analysis, then the bot's decisions on them."""
    await _guarded("news poll", lambda: poll_news(factory))
    await _guarded("news analysis", lambda: analyze_pending(factory))
    await _guarded("autotrader", lambda: run_autotrader(factory))
    await _guarded("approval expiry", lambda: expire_approvals(factory))


async def daily_forecasts(factory: async_sessionmaker[AsyncSession]) -> int:
    public = get_public_market()
    if public is None:
        return 0
    async with factory() as session:
        return await record_daily_forecasts(session, public, get_news_feed(), get_news_reader())


async def inline_worker(
    factory: async_sessionmaker[AsyncSession],
    stop: asyncio.Event,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    settings = get_settings()
    next_poll = next_forecast = next_news = next_report = next_outcome = clock()
    news_every = max(settings.news_poll_interval_seconds, BOT_INTERVAL_SECONDS // 2)
    while not stop.is_set():
        try:
            await run_tick(factory)
            # Read once per check; each job is scheduled before it runs, so a failing
            # one is not retried every tick.
            now = clock()
            if now >= next_news:
                next_news = now + news_every
                await news_and_bot(factory)
            if now >= next_report:
                next_report = now + REPORT_CHECK_SECONDS
                await _guarded("daily reports", lambda: daily_reports(factory))
            if now >= next_outcome:
                # How the bot's headlines turned out; 1-hour results need a timely check.
                next_outcome = now + OUTCOME_CHECK_SECONDS
                await _guarded("news outcomes", lambda: update_news_outcomes(factory))
            if now >= next_forecast:
                # Hourly is plenty: only coins without a call for today do any work.
                next_forecast = now + FORECAST_CHECK_SECONDS
                await daily_forecasts(factory)
            if settings.execution_mode is not ExecutionMode.MOCK and now >= next_poll:
                next_poll = now + settings.source_poll_interval_seconds
                await poll_sources(factory, settings)
        except Exception:
            logger.exception("inline worker tick failed")
        try:
            await asyncio.wait_for(stop.wait(), settings.worker_interval_seconds)
        except TimeoutError:
            continue
