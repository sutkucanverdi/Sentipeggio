"""The news bot ("Otomatik Pilot"): settings, decisions, approvals and reports."""

from dataclasses import asdict
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, SessionDep, SlidingWindowLimiter
from app.autotrader.activity import bot_activity
from app.autotrader.jobs import build_report_writer, get_bot_service
from app.autotrader.reports import ReportWriter, generate_report
from app.autotrader.service import BotService, DecisionConflict, DecisionNotFound
from app.autotrader.track import track_report
from app.core.config import get_settings
from app.core.constants import HARD_MAX_LEVERAGE
from app.db.base import utcnow
from app.models import BotDecision, BotReport, NewsArticle, RiskProfile, UserExchangeKey

router = APIRouter(prefix="/api/v1")

# Each on-demand report may cost an LLM call.
report_limiter = SlidingWindowLimiter(limit=6, window_seconds=3600)

DECISION_STATUSES = (
    "skipped",
    "awaiting_approval",
    "approved",
    "rejected",
    "expired",
    "executed",
    "blocked",
    "failed",
)


def bot_service() -> BotService:
    return get_bot_service()


def report_writer() -> ReportWriter:
    return build_report_writer()


BotServiceDep = Annotated[BotService, Depends(bot_service)]
ReportWriterDep = Annotated[ReportWriter, Depends(report_writer)]


# --- schemas ---------------------------------------------------------------------------
class BotSettingsIn(BaseModel):
    news_trading_enabled: bool
    min_news_impact: int = Field(ge=0, le=100)
    approval_mode: Literal["auto", "always", "threshold"]
    approval_above_margin_usd: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    approval_above_leverage: int = Field(ge=1, le=HARD_MAX_LEVERAGE)


class BotSettingsOut(BaseModel):
    news_trading_enabled: bool
    min_news_impact: int
    approval_mode: str
    approval_above_margin_usd: Decimal
    approval_above_leverage: int
    max_leverage: int
    kill_switch_active: bool
    environment: Literal["testnet", "live", "none"]
    live_trading_available: bool


class DecisionArticle(BaseModel):
    id: str
    title: str
    source: str
    url: str | None
    impact: int | None
    direction: str | None


class DecisionOut(BaseModel):
    id: str
    article: DecisionArticle | None
    symbol: str
    direction: str
    leverage: int
    confidence: int
    margin_usd: Decimal | None
    reasoning_tr: str
    status: str
    reason: str
    position_id: str | None
    created_at: datetime
    expires_at: datetime | None
    decided_at: datetime | None


class ReportOut(BaseModel):
    id: str
    period_start: datetime
    period_end: datetime
    body_tr: str
    model: str
    created_at: datetime


class TrackStatsOut(BaseModel):
    count: int
    hits: int
    hit_rate: float | None
    hit_low: float | None
    hit_high: float | None
    avg_return: float | None
    always_long_return: float | None


class TrackGroupOut(BaseModel):
    key: str
    label: str
    horizons: dict[str, TrackStatsOut]


class TrackRecentOut(BaseModel):
    symbol: str
    direction: str
    impact: int
    title: str
    source: str
    entry_at: datetime
    entry_price: Decimal | None
    moves: dict[str, float | None]


class TrackRecordOut(BaseModel):
    min_impact: int
    fee_round_trip: float
    verdict: str
    verdict_level: Literal["waiting", "no_edge", "edge"]
    groups: list[TrackGroupOut]
    recent: list[TrackRecentOut]
    recorded: int
    pending: int


class ActivityOut(BaseModel):
    hours: int
    collected: int
    read_by_ai: int
    fresh: int
    directional: int
    tradable: int
    above_threshold: int
    decisions: int
    executed: int
    best_impact: int | None
    min_impact: int
    last_collected_at: datetime | None
    last_read_at: datetime | None


# --- helpers -----------------------------------------------------------------------------
async def _profile(session: AsyncSession, user_id: str) -> RiskProfile:
    profile = await session.get(RiskProfile, user_id)
    if profile is None:
        profile = RiskProfile(user_id=user_id, auto_trade_enabled=False)
        session.add(profile)
        await session.commit()
    return profile


async def _settings_out(session: AsyncSession, profile: RiskProfile) -> BotSettingsOut:
    environment = await session.scalar(
        select(UserExchangeKey.environment)
        .where(UserExchangeKey.user_id == profile.user_id, UserExchangeKey.is_active.is_(True))
        .order_by(UserExchangeKey.created_at)
        .limit(1)
    )
    return BotSettingsOut(
        news_trading_enabled=profile.news_trading_enabled,
        min_news_impact=profile.min_news_impact,
        approval_mode=profile.approval_mode,
        approval_above_margin_usd=profile.approval_above_margin_usd,
        approval_above_leverage=profile.approval_above_leverage,
        max_leverage=profile.max_leverage,
        kill_switch_active=profile.kill_switch_active,
        environment=environment if environment in ("testnet", "live") else "none",
        live_trading_available=get_settings().live_trading_enabled,
    )


def _decision_out(decision: BotDecision, article: NewsArticle | None) -> DecisionOut:
    return DecisionOut(
        id=decision.id,
        article=DecisionArticle(
            id=article.id,
            title=article.title,
            source=article.source,
            url=article.url,
            impact=article.impact,
            direction=article.direction,
        )
        if article is not None
        else None,
        symbol=decision.symbol,
        direction=decision.direction,
        leverage=decision.leverage,
        confidence=decision.confidence,
        margin_usd=decision.margin_usd,
        reasoning_tr=decision.reasoning_tr,
        status=decision.status,
        reason=decision.reason,
        position_id=decision.position_id,
        created_at=decision.created_at,
        expires_at=decision.expires_at,
        decided_at=decision.decided_at,
    )


async def _with_article(session: AsyncSession, decision: BotDecision) -> DecisionOut:
    article = await session.get(NewsArticle, decision.article_id) if decision.article_id else None
    return _decision_out(decision, article)


def _report_out(report: BotReport) -> ReportOut:
    return ReportOut(
        id=report.id,
        period_start=report.period_start,
        period_end=report.period_end,
        body_tr=report.body_tr,
        model=report.model,
        created_at=report.created_at,
    )


# --- settings ----------------------------------------------------------------------------
@router.get("/bot/settings", response_model=BotSettingsOut)
async def get_bot_settings(session: SessionDep, user: CurrentUser) -> BotSettingsOut:
    return await _settings_out(session, await _profile(session, user.id))


@router.put("/bot/settings", response_model=BotSettingsOut)
async def put_bot_settings(
    body: BotSettingsIn, session: SessionDep, user: CurrentUser
) -> BotSettingsOut:
    profile = await _profile(session, user.id)
    profile.news_trading_enabled = body.news_trading_enabled
    profile.min_news_impact = body.min_news_impact
    profile.approval_mode = body.approval_mode
    profile.approval_above_margin_usd = body.approval_above_margin_usd
    profile.approval_above_leverage = body.approval_above_leverage
    await session.commit()
    return await _settings_out(session, profile)


# --- decisions ---------------------------------------------------------------------------
@router.get("/bot/decisions", response_model=list[DecisionOut])
async def list_decisions(
    session: SessionDep,
    user: CurrentUser,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[DecisionOut]:
    query = (
        select(BotDecision, NewsArticle)
        .outerjoin(NewsArticle, NewsArticle.id == BotDecision.article_id)
        .where(BotDecision.user_id == user.id)
    )
    if status_filter:
        if status_filter not in DECISION_STATUSES:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "unknown status")
        query = query.where(BotDecision.status == status_filter)
    rows = await session.execute(
        query.order_by(BotDecision.created_at.desc(), BotDecision.id.desc()).limit(limit)
    )
    return [_decision_out(decision, article) for decision, article in rows.all()]


async def _act(
    action: Literal["approve", "reject"],
    decision_id: str,
    session: AsyncSession,
    user_id: str,
    service: BotService,
) -> DecisionOut:
    try:
        if action == "approve":
            decision = await service.approve(session, user_id, decision_id)
        else:
            decision = await service.reject(session, user_id, decision_id)
    except DecisionNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "decision not found") from exc
    except DecisionConflict as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT, {"code": exc.code, "message": exc.message}
        ) from exc
    return await _with_article(session, decision)


@router.post("/bot/decisions/{decision_id}/approve", response_model=DecisionOut)
async def approve_decision(
    decision_id: str, session: SessionDep, user: CurrentUser, service: BotServiceDep
) -> DecisionOut:
    return await _act("approve", decision_id, session, user.id, service)


@router.post("/bot/decisions/{decision_id}/reject", response_model=DecisionOut)
async def reject_decision(
    decision_id: str, session: SessionDep, user: CurrentUser, service: BotServiceDep
) -> DecisionOut:
    return await _act("reject", decision_id, session, user.id, service)


# --- activity ----------------------------------------------------------------------------
@router.get("/bot/activity", response_model=ActivityOut)
async def get_activity(
    session: SessionDep,
    user: CurrentUser,
    hours: Annotated[int, Query(ge=1, le=168)] = 24,
) -> ActivityOut:
    """How many headlines reached each of the bot's gates, so silence can be explained."""
    activity = await bot_activity(session, await _profile(session, user.id), utcnow(), hours)
    return ActivityOut(**asdict(activity))


# --- track record ------------------------------------------------------------------------
@router.get("/bot/track-record", response_model=TrackRecordOut)
async def get_track_record(session: SessionDep, user: CurrentUser) -> TrackRecordOut:
    """How the headlines the bot reads turned out on the real price afterwards."""
    profile = await _profile(session, user.id)
    report = await track_report(
        session, user.id, profile.min_news_impact, get_settings().exchange_fee_rate
    )
    return TrackRecordOut.model_validate(asdict(report))


# --- reports -----------------------------------------------------------------------------
@router.get("/bot/reports", response_model=list[ReportOut])
async def list_reports(
    session: SessionDep,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> list[ReportOut]:
    rows = await session.execute(
        select(BotReport)
        .where(BotReport.user_id == user.id)
        .order_by(BotReport.created_at.desc())
        .limit(limit)
    )
    return [_report_out(report) for report in rows.scalars().all()]


@router.post("/bot/reports", response_model=ReportOut)
async def create_report(
    session: SessionDep,
    user: CurrentUser,
    service: BotServiceDep,
    writer: ReportWriterDep,
) -> ReportOut:
    if not report_limiter.allow(user.id):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Çok sık rapor istendi; lütfen biraz sonra tekrar deneyin.",
        )
    report = await generate_report(
        session, user.id, writer, service.notifier_factory(), service.clock()
    )
    return _report_out(report)
