"""Worker hooks for the news bot; the manager wires them into ``app/services/jobs.py``."""

from collections.abc import Callable
from datetime import datetime
from functools import lru_cache

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.autotrader.decider import Decider, GeminiClient, GeminiDecider, RuleDecider
from app.autotrader.reports import (
    GeminiReportWriter,
    ReportWriter,
    TemplateReportWriter,
    daily,
)
from app.autotrader.service import BotService
from app.autotrader.track import update_outcomes
from app.core.config import get_settings
from app.db.base import utcnow
from app.services.runtime import build_orchestrator, get_notifier, get_public_market


@lru_cache
def _gemini() -> GeminiClient | None:
    settings = get_settings()
    if not settings.gemini_api_key:
        return None
    return GeminiClient(settings.gemini_api_key, settings.gemini_model)


def build_decider() -> Decider:
    client = _gemini()
    return GeminiDecider(client) if client is not None else RuleDecider()


def build_report_writer() -> ReportWriter:
    client = _gemini()
    return GeminiReportWriter(client) if client is not None else TemplateReportWriter()


@lru_cache
def get_bot_service() -> BotService:
    """One per process, so the article watermark survives between runs."""
    return BotService(
        decider=build_decider(),
        orchestrator_factory=build_orchestrator,
        market_factory=get_public_market,
        notifier_factory=get_notifier,
        approval_ttl_minutes=get_settings().approval_ttl_minutes,
    )


async def run_autotrader(
    factory: async_sessionmaker[AsyncSession], service: BotService | None = None
) -> int:
    """Decide on newly analysed articles for every eligible user; returns decisions made."""
    return await (service or get_bot_service()).run(factory)


async def expire_approvals(
    factory: async_sessionmaker[AsyncSession], service: BotService | None = None
) -> int:
    """Marks approvals that waited too long as expired; returns how many."""
    return await (service or get_bot_service()).expire(factory)


async def update_news_outcomes(
    factory: async_sessionmaker[AsyncSession], clock: Callable[[], datetime] = utcnow
) -> int:
    """Records new headlines and fills in their later real prices; returns rows changed."""
    market = get_public_market()
    if market is None:
        return 0
    async with factory() as session:
        return await update_outcomes(session, market, clock())


async def daily_reports(
    factory: async_sessionmaker[AsyncSession],
    writer: ReportWriter | None = None,
    service: BotService | None = None,
) -> int:
    """One report per user per UTC day for users with the news bot on; returns how many."""
    bot = service or get_bot_service()
    return await daily(
        factory, writer or build_report_writer(), bot.notifier_factory, clock=bot.clock
    )
