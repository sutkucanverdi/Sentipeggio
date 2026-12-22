"""Celery entry point: ``celery -A app.worker worker -B -l info``."""

import asyncio

from celery import Celery
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.pool import NullPool

from app.autotrader.jobs import daily_reports, update_news_outcomes
from app.core.config import ExecutionMode, get_settings
from app.db.session import build_engine
from app.services.jobs import (
    BOT_INTERVAL_SECONDS,
    FORECAST_CHECK_SECONDS,
    OUTCOME_CHECK_SECONDS,
    REPORT_CHECK_SECONDS,
    daily_forecasts,
    news_and_bot,
    poll_sources,
    run_tick,
)

settings = get_settings()

celery_app = Celery("sentipeggio", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    timezone="UTC",
    beat_schedule={
        "tick": {"task": "sentipeggio.tick", "schedule": settings.worker_interval_seconds},
        "poll-sources": {
            "task": "sentipeggio.poll_sources",
            "schedule": float(settings.source_poll_interval_seconds),
        },
        # The same jobs the API's inline worker runs, so this profile is complete.
        "news-and-bot": {
            "task": "sentipeggio.news_and_bot",
            "schedule": float(max(settings.news_poll_interval_seconds, BOT_INTERVAL_SECONDS // 2)),
        },
        "news-outcomes": {
            "task": "sentipeggio.news_outcomes",
            "schedule": float(OUTCOME_CHECK_SECONDS),
        },
        "daily-reports": {
            "task": "sentipeggio.daily_reports",
            "schedule": float(REPORT_CHECK_SECONDS),
        },
        "forecasts": {"task": "sentipeggio.forecasts", "schedule": float(FORECAST_CHECK_SECONDS)},
    },
)


def _run(job):  # noqa: ANN001, ANN202
    """Each task gets its own event loop, so connections must not be pooled across tasks."""

    async def wrapper():  # noqa: ANN202
        engine = build_engine(get_settings().database_url, poolclass=NullPool)
        try:
            return await job(async_sessionmaker(engine, expire_on_commit=False))
        finally:
            await engine.dispose()

    return asyncio.run(wrapper())


SKIPPED = "skipped: the API process runs the jobs (RUN_INLINE_WORKER=true or mock mode)"


def _api_runs_jobs() -> bool:
    """True when this worker must stay idle.

    The per-user trading lock lives inside one process. Two processes running the jobs
    could open the same trade twice, so the worker works only once the API's own loop is
    switched off. Mock venues exist only in the API process as well.
    """
    current = get_settings()
    return current.run_inline_worker or current.execution_mode is ExecutionMode.MOCK


@celery_app.task(name="sentipeggio.tick")
def tick() -> dict:
    if _api_runs_jobs():
        return {"skipped": SKIPPED}
    result = _run(run_tick)
    return {"confirmed": result.confirmed, "managed": result.managed}


@celery_app.task(name="sentipeggio.poll_sources")
def poll() -> int:
    if _api_runs_jobs():
        return 0
    return _run(lambda factory: poll_sources(factory, get_settings()))


@celery_app.task(name="sentipeggio.news_and_bot")
def news() -> str:
    if _api_runs_jobs():
        return SKIPPED
    _run(news_and_bot)
    return "ok"


@celery_app.task(name="sentipeggio.news_outcomes")
def outcomes() -> int:
    return 0 if _api_runs_jobs() else _run(update_news_outcomes)


@celery_app.task(name="sentipeggio.daily_reports")
def reports() -> int:
    return 0 if _api_runs_jobs() else _run(daily_reports)


@celery_app.task(name="sentipeggio.forecasts")
def forecasts() -> int:
    return 0 if _api_runs_jobs() else _run(daily_forecasts)
