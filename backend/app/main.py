"""FastAPI application."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from app import __version__
from app.api.alerts import router as alerts_router
from app.api.ask import router as ask_router
from app.api.bot import router as bot_router
from app.api.deps import SlidingWindowLimiter, client_ip
from app.api.news import router as news_router
from app.api.outlook import router as outlook_router
from app.api.routes import router
from app.core.config import ExecutionMode, get_settings, quiet_http_client_logs
from app.db.migrations import migrate
from app.db.session import check_connection, get_engine, get_session_factory
from app.services.jobs import inline_worker
from app.services.outlook import ensure_major_coins
from app.trading.risk import RiskViolation

logger = logging.getLogger("sentipeggio")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level)
    quiet_http_client_logs()
    await migrate(get_engine())
    async with get_session_factory()() as session:
        await ensure_major_coins(session)
    stop = asyncio.Event()
    worker = None
    # The simulated venue exists only inside this process, so mock mode always ticks here.
    if settings.run_inline_worker or settings.execution_mode is ExecutionMode.MOCK:
        worker = asyncio.create_task(inline_worker(get_session_factory(), stop))
    logger.info("started in %s mode", settings.execution_mode.value)
    yield
    stop.set()
    if worker is not None:
        await worker
    await get_engine().dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version=__version__, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    limiter = SlidingWindowLimiter(settings.rate_limit_per_minute)
    app.state.rate_limiter = limiter

    @app.middleware("http")
    async def guard(request: Request, call_next) -> Response:  # noqa: ANN001
        request_id = uuid4().hex
        if request.url.path.startswith("/api/") and not limiter.allow(client_ip(request)):
            return JSONResponse(
                {"detail": "rate limit exceeded"},
                status.HTTP_429_TOO_MANY_REQUESTS,
                headers={"retry-after": "60"},
            )
        response = await call_next(request)
        response.headers["x-request-id"] = request_id
        response.headers["x-content-type-options"] = "nosniff"
        response.headers["x-frame-options"] = "DENY"
        response.headers["referrer-policy"] = "no-referrer"
        return response

    @app.exception_handler(RiskViolation)
    async def risk_violation(_request: Request, exc: RiskViolation) -> JSONResponse:
        return JSONResponse(
            {"detail": {"code": exc.code, "message": exc.message}},
            status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    @app.get("/health", tags=["ops"])
    async def health() -> dict:
        return {"status": "ok", "version": __version__}

    @app.get("/ready", tags=["ops"])
    async def ready() -> dict:
        try:
            await check_connection(get_engine())
        except Exception as exc:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database down") from exc
        return {"status": "ready"}

    app.include_router(router)
    app.include_router(ask_router)
    app.include_router(outlook_router)
    app.include_router(alerts_router)
    app.include_router(news_router)
    app.include_router(bot_router)
    return app


app = create_app()
