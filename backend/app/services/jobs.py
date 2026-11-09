"""Background jobs shared by the inline worker and Celery tasks."""

import asyncio
import logging
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import ExecutionMode, Settings, get_settings
from app.intelligence.detectors import RawEvent
from app.intelligence.sources import DefiLlamaUnlockSource, SnapshotSource
from app.models import Token
from app.services.runtime import build_orchestrator, build_trading_pipeline, get_market_data

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class TickResult:
    confirmed: int
    managed: int


async def run_tick(factory: async_sessionmaker[AsyncSession]) -> TickResult:
    async with factory() as session:
        confirmed = await build_trading_pipeline(session).recheck_pending()
    async with factory() as session:
        managed = await build_orchestrator(session).manage_open_positions()
    return TickResult(len(confirmed), managed)


async def poll_sources(factory: async_sessionmaker[AsyncSession], settings: Settings) -> int:
    """Pull public data and feed it to the pipeline. A failing source is skipped."""
    snapshot = SnapshotSource(settings.snapshot_graphql_url)
    unlocks = DefiLlamaUnlockSource(settings.defillama_base_url, settings.defillama_api_key)
    processed = 0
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
    return processed


async def inline_worker(
    factory: async_sessionmaker[AsyncSession], stop: asyncio.Event
) -> None:
    settings = get_settings()
    while not stop.is_set():
        try:
            await run_tick(factory)
            if settings.execution_mode is not ExecutionMode.MOCK:
                await poll_sources(factory, settings)
        except Exception:
            logger.exception("inline worker tick failed")
        try:
            await asyncio.wait_for(stop.wait(), settings.worker_interval_seconds)
        except TimeoutError:
            continue
