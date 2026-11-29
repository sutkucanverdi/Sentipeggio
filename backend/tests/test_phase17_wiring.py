"""Manager wiring: routes, worker jobs and the bot's choice of articles."""

from datetime import UTC, datetime, timedelta

from app.autotrader.jobs import get_bot_service
from app.main import create_app
from app.models import NewsArticle
from app.news.analyzer import FALLBACK_MODEL
from app.services import jobs

NOW = datetime.now(UTC)


def article(key: str, model: str) -> NewsArticle:
    return NewsArticle(
        dedupe_key=key,
        source="test",
        title=key,
        fetched_at=NOW,
        coins=["BTC"],
        analyzed_at=NOW,
        impact=95,
        direction="long",
        main_coin="BTC",
        analysis_model=model,
    )


async def test_the_bot_ignores_keyword_rule_readings(session):
    session.add_all([article("rules", FALLBACK_MODEL), article("llm", "gemini-test")])
    await session.commit()
    seen = await get_bot_service()._new_articles(session, NOW - timedelta(minutes=5))
    assert [a.title for a in seen] == ["llm"]


def test_news_and_bot_routes_are_served():
    paths = set(create_app().openapi()["paths"])
    for path in (
        "/api/v1/news",
        "/api/v1/news/stream",
        "/api/v1/bot/settings",
        "/api/v1/bot/decisions",
        "/api/v1/exchange-keys/{key_id}/account",
    ):
        assert path in paths, path


async def test_one_failing_job_does_not_skip_the_rest(monkeypatch):
    ran = []

    async def boom(_factory):
        raise RuntimeError("down")

    async def ok(name):
        async def job(_factory):
            ran.append(name)
            return 0

        return job

    monkeypatch.setattr(jobs, "poll_news", boom)
    monkeypatch.setattr(jobs, "analyze_pending", await ok("analyze"))
    monkeypatch.setattr(jobs, "run_autotrader", await ok("bot"))
    monkeypatch.setattr(jobs, "expire_approvals", await ok("expire"))
    await jobs.news_and_bot(None)
    assert ran == ["analyze", "bot", "expire"]


async def test_the_bot_ignores_news_older_than_two_hours(session):
    old = article("old", "gemini-test")
    old.published_at = NOW - timedelta(hours=5)
    fresh = article("fresh", "gemini-test")
    fresh.published_at = NOW - timedelta(minutes=20)
    session.add_all([old, fresh])
    await session.commit()
    seen = await get_bot_service()._new_articles(session, NOW - timedelta(minutes=5))
    assert [a.title for a in seen] == ["fresh"]
