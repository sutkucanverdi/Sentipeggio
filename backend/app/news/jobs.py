"""Worker hooks: fetch and store news, then analyse what is new.

The source registry and the analyst are built lazily from settings the first time they
are needed; tests replace them with ``set_registry`` / ``set_analyzer``.
"""

import logging

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.news.analyzer import GeminiAnalyzer, NewsAnalyzer
from app.news.sources import SourceRegistry, build_registry
from app.news.store import store_articles

logger = logging.getLogger(__name__)

_registry: SourceRegistry | None = None
_analyzer: NewsAnalyzer | None = None


def get_registry() -> SourceRegistry:
    global _registry
    if _registry is None:
        _registry = build_registry(get_settings())
    return _registry


def set_registry(registry: SourceRegistry | None) -> None:
    global _registry
    _registry = registry


def get_analyzer() -> NewsAnalyzer:
    global _analyzer
    if _analyzer is None:
        settings = get_settings()
        gemini = (
            GeminiAnalyzer(settings.gemini_api_key, settings.gemini_model)
            if settings.gemini_api_key
            else None
        )
        _analyzer = NewsAnalyzer(gemini)
    return _analyzer


def set_analyzer(analyzer: NewsAnalyzer | None) -> None:
    global _analyzer
    _analyzer = analyzer


async def poll_news(factory: async_sessionmaker[AsyncSession]) -> int:
    """Fetches every source, stores the new recent articles and returns how many."""
    raws = await get_registry().fetch_all()
    async with factory() as session:
        stored = await store_articles(session, raws)
    if stored:
        logger.info("stored %d new news articles", len(stored))
    return len(stored)


async def analyze_pending(factory: async_sessionmaker[AsyncSession]) -> int:
    """Analyses one batch of unread articles (at most one Gemini call) and returns how many."""
    async with factory() as session:
        return await get_analyzer().analyze_pending(session)
