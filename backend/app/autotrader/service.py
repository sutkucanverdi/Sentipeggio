"""The news bot's main loop, approvals and execution.

Every step leaves a ``BotDecision`` row, so the user can always see why the bot did or did
not trade. Trades go through ``ExecutionOrchestrator.open_manual``: the risk engine still
sizes them, caps leverage and places the stop and both take-profits.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Protocol

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.autotrader import messages
from app.autotrader.decider import (
    ArticleFacts,
    Decider,
    DecisionRequest,
    MarketFacts,
    PriceSource,
    UserLimits,
    gather_market,
)
from app.autotrader.policy import approval_verdict, estimated_margin
from app.db.base import utcnow
from app.models import (
    BotDecision,
    NewsArticle,
    Position,
    RiskProfile,
    Token,
    User,
    UserExchangeKey,
)
from app.models.enums import PositionStatus, SignalDirection
from app.news.analyzer import FALLBACK_MODEL as KEYWORD_RULES_MODEL
from app.trading.risk import RiskViolation

logger = logging.getLogger(__name__)

FIRST_RUN_LOOKBACK = timedelta(minutes=30)
TRADE_DIRECTIONS = ("long", "short")

AWAITING = "awaiting_approval"


class Orchestrator(Protocol):
    async def open_manual(
        self,
        user_id: str,
        token: Token,
        direction: SignalDirection,
        leverage: int,
        request_id: str,
    ) -> Any: ...


class UserNotifier(Protocol):
    async def notify_user(
        self, session: AsyncSession, user_id: str, event: str, message: str
    ) -> int: ...


class DecisionNotFound(LookupError):
    pass


class DecisionConflict(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


# Older news is history, not a trading signal; markets price headlines in minutes.
MAX_NEWS_AGE_FOR_TRADING = timedelta(hours=2)


@dataclass(frozen=True, slots=True)
class _ArticleView:
    id: str
    title: str
    source: str
    summary_tr: str
    impact: int
    direction: str
    coin: str
    analyzed_at: datetime


@dataclass
class BotService:
    decider: Decider
    orchestrator_factory: Callable[[AsyncSession], Orchestrator]
    market_factory: Callable[[], PriceSource | None]
    notifier_factory: Callable[[], UserNotifier | None]
    approval_ttl_minutes: int = 15
    clock: Callable[[], datetime] = utcnow
    # Analysed-at time of the newest article already handled, kept per process. The
    # (user, article) uniqueness check below makes a restart or a second worker harmless.
    watermark: datetime | None = field(default=None)

    # --- main loop ---------------------------------------------------------------------
    async def run(self, factory: async_sessionmaker[AsyncSession]) -> int:
        """Handle articles analysed since the last run; returns decisions recorded."""
        now = self.clock()
        since = self.watermark or now - FIRST_RUN_LOOKBACK
        async with factory() as session:
            articles = await self._new_articles(session, since)
            user_ids = await self._candidate_users(session)
            tradable = {
                coin.upper()
                for coin in (
                    await session.execute(select(Token.symbol).where(Token.cex_symbol.is_not(None)))
                ).scalars()
            }
        if not articles:
            return 0
        recorded = 0
        for article in articles:
            # Only coins with an exchange market can be traded; never invent a token.
            if user_ids and article.coin in tradable:
                recorded += await self._handle_article(factory, article, user_ids)
            self.watermark = max(self.watermark or since, article.analyzed_at)
        return recorded

    async def _new_articles(self, session: AsyncSession, since: datetime) -> list[_ArticleView]:
        rows = await session.execute(
            select(NewsArticle)
            .where(
                NewsArticle.analyzed_at.is_not(None),
                NewsArticle.analyzed_at > since,
                NewsArticle.impact.is_not(None),
                NewsArticle.direction.in_(TRADE_DIRECTIONS),
                NewsArticle.main_coin.is_not(None),
                # Keyword rules can pick the wrong coin; only an LLM reading may trade.
                NewsArticle.analysis_model != KEYWORD_RULES_MODEL,
                # A backlog analysed late must not pass old news off as fresh.
                func.coalesce(NewsArticle.published_at, NewsArticle.fetched_at)
                >= self.clock() - MAX_NEWS_AGE_FOR_TRADING,
            )
            .order_by(NewsArticle.analyzed_at)
            .limit(200)
        )
        return [
            _ArticleView(
                id=row.id,
                title=row.title,
                source=row.source,
                summary_tr=row.summary_tr or row.summary or "",
                impact=int(row.impact or 0),
                direction=row.direction or "neutral",
                coin=(row.main_coin or "").strip().upper(),
                analyzed_at=row.analyzed_at,  # type: ignore[arg-type]
            )
            for row in rows.scalars().all()
            # Recheck persisted readings too, including ones analysed before this guard.
            if (row.main_coin or "").strip().upper() in (row.coins or [])
        ]

    async def _candidate_users(self, session: AsyncSession) -> list[str]:
        keyed = select(UserExchangeKey.user_id).where(UserExchangeKey.is_active.is_(True))
        rows = await session.execute(
            select(RiskProfile.user_id)
            .join(User, User.id == RiskProfile.user_id)
            .where(
                User.is_active.is_(True),
                RiskProfile.news_trading_enabled.is_(True),
                RiskProfile.kill_switch_active.is_(False),
                RiskProfile.user_id.in_(keyed),
            )
            .order_by(RiskProfile.user_id)
        )
        return list(rows.scalars().all())

    async def _handle_article(
        self,
        factory: async_sessionmaker[AsyncSession],
        article: _ArticleView,
        user_ids: list[str],
    ) -> int:
        market: MarketFacts | None = None
        recorded = 0
        for user_id in user_ids:
            try:
                async with factory() as session:
                    token = await find_token(session, article.coin)
                    if token is None:
                        return recorded
                    profile = await session.get(RiskProfile, user_id)
                    if profile is None or article.impact < profile.min_news_impact:
                        continue
                    if market is None:
                        market = await gather_market(self.market_factory(), token.symbol)
                    recorded += await self._handle_user(session, profile, article, token, market)
            except Exception as exc:  # noqa: BLE001 - one user's failure stays theirs
                logger.error(
                    "autotrader: user %s article %s failed: %s",
                    user_id,
                    article.id,
                    type(exc).__name__,
                )
        return recorded

    async def _handle_user(
        self,
        session: AsyncSession,
        profile: RiskProfile,
        article: _ArticleView,
        token: Token,
        market: MarketFacts,
    ) -> int:
        user_id = profile.user_id
        if not profile.news_trading_enabled or profile.kill_switch_active:
            return 0
        if not await _has_active_key(session, user_id):
            return 0
        # One decision per user and article, whatever it was: no repeats, no spam.
        if await session.scalar(
            select(BotDecision.id).where(
                BotDecision.user_id == user_id, BotDecision.article_id == article.id
            )
        ):
            return 0

        now = self.clock()
        symbol = token.symbol.upper()
        skip = await self._skip_reason(session, user_id, token, now)
        if skip:
            session.add(
                BotDecision(
                    user_id=user_id,
                    article_id=article.id,
                    symbol=symbol,
                    direction="none",
                    status="skipped",
                    reason=skip,
                    reasoning_tr=messages.skipped_reasoning(skip),
                    decided_at=now,
                )
            )
            await session.commit()
            return 1

        limits = UserLimits(
            max_leverage=int(profile.max_leverage),
            max_capital_per_trade=Decimal(profile.max_capital_per_trade),
        )
        idea = await self.decider.decide(
            DecisionRequest(
                symbol=symbol,
                article=ArticleFacts(
                    title=article.title,
                    source=article.source,
                    summary_tr=article.summary_tr,
                    impact=article.impact,
                    direction=article.direction,
                ),
                market=market,
                limits=limits,
            )
        )
        decision = BotDecision(
            user_id=user_id,
            article_id=article.id,
            symbol=symbol,
            direction=idea.direction,
            leverage=idea.leverage,
            confidence=idea.confidence,
            reasoning_tr=idea.reasoning_tr,
            model=idea.model,
        )
        if not idea.trade:
            decision.status = "skipped"
            decision.reason = "no_trade"
            decision.decided_at = now
            session.add(decision)
            await session.commit()
            return 1

        orchestrator = self.orchestrator_factory(session)
        equity = await account_equity(orchestrator, user_id)
        decision.margin_usd = estimated_margin(equity, profile)
        verdict = approval_verdict(profile, decision.leverage, decision.margin_usd)
        if verdict.needs_approval:
            decision.status = AWAITING
            decision.reason = verdict.reason
            decision.expires_at = now + timedelta(minutes=self.approval_ttl_minutes)
            session.add(decision)
            await session.commit()
            await self._notify(
                session,
                user_id,
                "bot_approval_needed",
                messages.awaiting_message(
                    symbol,
                    decision.direction,
                    decision.leverage,
                    decision.expires_at,
                    self.approval_ttl_minutes,
                ),
            )
            return 1

        decision.status = "approved"
        decision.reason = verdict.reason
        decision.decided_at = now
        session.add(decision)
        await session.commit()
        await self._execute(session, orchestrator, decision.id, token)
        return 1

    async def _skip_reason(
        self, session: AsyncSession, user_id: str, token: Token, now: datetime
    ) -> str:
        if token.cex_symbol and await session.scalar(
            select(Position.id).where(
                Position.user_id == user_id,
                Position.symbol == token.cex_symbol,
                Position.status == PositionStatus.OPEN,
            )
        ):
            return "open_position"
        pending = await session.scalar(
            select(BotDecision.id).where(
                BotDecision.user_id == user_id,
                BotDecision.symbol == token.symbol.upper(),
                BotDecision.status == AWAITING,
                (BotDecision.expires_at.is_(None)) | (BotDecision.expires_at > now),
            )
        )
        return "pending_approval" if pending else ""

    # --- execution -----------------------------------------------------------------------
    async def _execute(
        self,
        session: AsyncSession,
        orchestrator: Orchestrator,
        decision_id: str,
        token: Token,
    ) -> BotDecision:
        decision = await _reload(session, decision_id)
        user_id, symbol = decision.user_id, decision.symbol
        direction, leverage = decision.direction, decision.leverage
        position_id: str | None = None
        try:
            outcome = await orchestrator.open_manual(
                user_id,
                token,
                SignalDirection(direction),
                leverage,
                request_id=decision_id,
            )
        except RiskViolation as exc:
            await session.rollback()
            status, reason = "blocked", exc.code
        except Exception as exc:  # noqa: BLE001 - recorded on the row, never propagated
            await session.rollback()
            logger.error("autotrader: open_manual failed for %s: %s", user_id, type(exc).__name__)
            status, reason = "failed", type(exc).__name__
        else:
            outcome_status = str(getattr(outcome, "status", "") or "")
            reason = str(getattr(outcome, "reason", "") or "")
            if outcome_status == "filled":
                status, position_id = "executed", getattr(outcome, "position_id", None)
            elif outcome_status in ("blocked", "rejected", "duplicate"):
                status, reason = "blocked", reason or outcome_status
            else:
                status, reason = "failed", reason or outcome_status or "unknown"

        decision = await _reload(session, decision_id)
        decision.status = status
        decision.reason = reason[:300]
        decision.decided_at = decision.decided_at or self.clock()
        if position_id:
            decision.position_id = position_id
            position = await session.get(Position, position_id)
            if position is not None:
                decision.margin_usd = position.margin_usd
                decision.leverage = position.leverage
        await session.commit()

        if status == "executed":
            event = "bot_trade_opened"
            text = messages.executed_message(
                symbol, direction, decision.leverage, decision.reasoning_tr
            )
        elif status == "blocked":
            event, text = "bot_trade_blocked", messages.blocked_message(symbol, reason)
        else:
            event, text = "bot_trade_failed", messages.failed_message(symbol)
        await self._notify(session, user_id, event, text)
        return decision

    # --- approvals -------------------------------------------------------------------------
    async def approve(self, session: AsyncSession, user_id: str, decision_id: str) -> BotDecision:
        decision = await self._claim(session, user_id, decision_id, "approved")
        profile = await session.get(RiskProfile, user_id, populate_existing=True)
        if profile is None or profile.kill_switch_active:
            return await self._finish_blocked(session, decision, "kill_switch")
        token = await find_token(session, decision.symbol)
        if token is None:
            return await self._finish_blocked(session, decision, "no_market")
        orchestrator = self.orchestrator_factory(session)
        return await self._execute(session, orchestrator, decision.id, token)

    async def reject(self, session: AsyncSession, user_id: str, decision_id: str) -> BotDecision:
        decision = await self._claim(session, user_id, decision_id, "rejected")
        decision.reason = "user_rejected"
        await session.commit()
        return decision

    async def _claim(
        self, session: AsyncSession, user_id: str, decision_id: str, new_status: str
    ) -> BotDecision:
        """Moves an awaiting decision to ``new_status`` exactly once, or raises."""
        decision = await session.get(BotDecision, decision_id)
        # Someone else's decision looks exactly like a missing one.
        if decision is None or decision.user_id != user_id:
            raise DecisionNotFound(decision_id)
        now = self.clock()
        if decision.status != AWAITING:
            raise DecisionConflict("not_awaiting", "Bu öneri artık onay beklemiyor.")
        if decision.expires_at is not None and decision.expires_at <= now:
            decision.status = "expired"
            decision.decided_at = now
            await session.commit()
            raise DecisionConflict("expired", "Bu önerinin süresi doldu.")
        claimed = await session.execute(
            update(BotDecision)
            .where(BotDecision.id == decision_id, BotDecision.status == AWAITING)
            .values(status=new_status, decided_at=now)
        )
        if claimed.rowcount != 1:  # type: ignore[attr-defined]
            await session.rollback()
            raise DecisionConflict("not_awaiting", "Bu öneri artık onay beklemiyor.")
        await session.commit()
        return await _reload(session, decision_id)

    async def _finish_blocked(
        self, session: AsyncSession, decision: BotDecision, code: str
    ) -> BotDecision:
        decision.status = "blocked"
        decision.reason = code
        await session.commit()
        await self._notify(
            session,
            decision.user_id,
            "bot_trade_blocked",
            messages.blocked_message(decision.symbol, code),
        )
        return decision

    async def expire(self, factory: async_sessionmaker[AsyncSession]) -> int:
        now = self.clock()
        async with factory() as session:
            result = await session.execute(
                update(BotDecision)
                .where(
                    BotDecision.status == AWAITING,
                    BotDecision.expires_at.is_not(None),
                    BotDecision.expires_at <= now,
                )
                .values(status="expired", decided_at=now)
            )
            await session.commit()
            return int(result.rowcount or 0)  # type: ignore[attr-defined]

    # --- helpers -------------------------------------------------------------------------
    async def _notify(self, session: AsyncSession, user_id: str, event: str, text: str) -> None:
        notifier = self.notifier_factory()
        if notifier is None:
            return
        try:
            await notifier.notify_user(session, user_id, event, text)
        except Exception as exc:  # noqa: BLE001 - an alert never affects trading
            logger.warning("autotrader: notification failed: %s", type(exc).__name__)


async def _reload(session: AsyncSession, decision_id: str) -> BotDecision:
    decision = await session.get(BotDecision, decision_id, populate_existing=True)
    if decision is None:
        raise DecisionNotFound(decision_id)
    return decision


async def _has_active_key(session: AsyncSession, user_id: str) -> bool:
    return (
        await session.scalar(
            select(UserExchangeKey.id)
            .where(UserExchangeKey.user_id == user_id, UserExchangeKey.is_active.is_(True))
            .limit(1)
        )
    ) is not None


async def find_token(session: AsyncSession, symbol: str) -> Token | None:
    """A tradable token for the coin symbol; None when there is no exchange market."""
    if not symbol:
        return None
    return await session.scalar(
        select(Token)
        .where(func.upper(Token.symbol) == symbol.upper(), Token.cex_symbol.is_not(None))
        .order_by(Token.created_at)
        .limit(1)
    )


async def account_equity(orchestrator: object, user_id: str) -> Decimal | None:
    """USDT equity from the orchestrator, or None when it cannot say."""
    method = getattr(orchestrator, "account_equity", None)
    if method is None:
        return None
    try:
        value = await method(user_id)
    except Exception as exc:  # noqa: BLE001 - unknown equity means "ask the user"
        logger.info("autotrader: equity unavailable: %s", type(exc).__name__)
        return None
    return Decimal(value) if value is not None else None
