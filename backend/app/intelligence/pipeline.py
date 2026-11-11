"""Signal pipeline: event -> rules -> RAG + LLM -> market confirmation."""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import ConfirmationMode
from app.intelligence.analyst import Analyst, AnalystUnavailable, LlmAssessment
from app.intelligence.confirmation import (
    composite_score,
    evaluate_confirmation,
    review_assessment,
)
from app.intelligence.detectors import DetectorConfig, RawEvent, SignalCandidate, detect
from app.intelligence.documents import RetrievedChunk, search_chunks
from app.intelligence.embeddings import EmbeddingError, EmbeddingProvider
from app.intelligence.market_data import MarketDataError, MarketDataProvider
from app.models import SignalEvent, Token
from app.models.enums import SignalDirection, SignalStatus

logger = logging.getLogger(__name__)

OnConfirmed = Callable[[SignalEvent], Awaitable[None]]


@dataclass(frozen=True)
class PipelineConfig:
    confirmation_mode: ConfirmationMode = ConfirmationMode.PRICE_REQUIRED
    market_data_max_age: timedelta = timedelta(seconds=120)
    signal_ttl: timedelta = timedelta(minutes=90)
    context_chunks: int = 5


# Identifiers, timestamps and bookkeeping carry no meaning for document retrieval.
_QUERY_SKIPPED_FACTS = {"tx_hash", "proposal_id", "unlock_at", "llm_model"}
_QUERY_MAX_CHARS = 400


def _is_number(text: str) -> bool:
    try:
        float(text)
    except ValueError:
        return False
    return True


def retrieval_query(candidate: SignalCandidate) -> str:
    """Title plus event type and the descriptive facts, as one short plain-text query."""
    title = " ".join(candidate.title.split())
    parts = [candidate.event_type.value.replace("_", " ")]
    for key in sorted(candidate.facts):
        value = candidate.facts[key]
        if key in _QUERY_SKIPPED_FACTS:
            continue
        if value is True:
            parts.append(key.replace("_", " "))
        elif isinstance(value, str) and not _is_number(value):
            parts.append(" ".join(value.replace("_", " ").split()))
    # Facts the title already spells out would only repeat words.
    extra = [part for part in dict.fromkeys(parts) if part and part.lower() not in title.lower()]
    return " ".join([title, *extra])[:_QUERY_MAX_CHARS]


class SignalPipeline:
    def __init__(
        self,
        session: AsyncSession,
        analyst: Analyst,
        embedder: EmbeddingProvider,
        market: MarketDataProvider,
        config: PipelineConfig | None = None,
        detector_config: DetectorConfig | None = None,
        on_confirmed: OnConfirmed | None = None,
    ) -> None:
        self.session = session
        self.analyst = analyst
        self.embedder = embedder
        self.market = market
        self.config = config or PipelineConfig()
        self.detector_config = detector_config or DetectorConfig()
        self.on_confirmed = on_confirmed

    async def process(self, event: RawEvent, now: datetime | None = None) -> SignalEvent | None:
        """Handle one raw event. Returns None when it is not signal-worthy or is unknown."""
        now = now or datetime.now(UTC)
        candidate = detect(event, self.detector_config)
        if candidate is None:
            return None

        token = await self._token(candidate.token_symbol)
        if token is None:
            logger.info("ignoring event for untracked token %s", candidate.token_symbol)
            return None

        existing = await self._by_dedupe_key(candidate.dedupe_key)
        if existing is not None:
            return existing

        signal = SignalEvent(
            dedupe_key=candidate.dedupe_key,
            token_id=token.id,
            event_type=candidate.event_type,
            direction=candidate.direction,
            source=candidate.source,
            title=candidate.title,
            payload=candidate.facts,
            rule_score=candidate.rule_score,
            composite_score=candidate.rule_score if candidate.direction is SignalDirection.NEUTRAL
            else 0,
            expires_at=now + self.config.signal_ttl,
        )
        self.session.add(signal)
        try:
            await self.session.commit()
        except IntegrityError:
            # Another worker stored the same event between our check and this insert.
            await self.session.rollback()
            return await self._by_dedupe_key(candidate.dedupe_key)

        if candidate.direction is SignalDirection.NEUTRAL:
            return signal

        try:
            snapshot = await self.market.snapshot(token)
            signal.baseline_price = event.reference_price or snapshot.price
            signal.last_price = snapshot.price
        except MarketDataError as exc:
            await self._reject(signal, f"no market data: {exc}")
            return signal

        await self._analyze(signal, candidate, token)
        await self.session.commit()
        if signal.status is SignalStatus.AWAITING_CONFIRMATION:
            await self._check_confirmation(signal, token, now)
        return signal

    async def recheck_pending(self, now: datetime | None = None) -> list[SignalEvent]:
        """Worker tick: expire stale signals, retry LLM calls, look for confirmation."""
        now = now or datetime.now(UTC)
        rows = await self.session.execute(
            select(SignalEvent).where(SignalEvent.status == SignalStatus.AWAITING_CONFIRMATION)
        )
        confirmed: list[SignalEvent] = []
        for signal in rows.scalars().all():
            if signal.expires_at is not None and signal.expires_at <= now:
                signal.status = SignalStatus.EXPIRED
                signal.rejection_reason = "no market confirmation before expiry"
                await self.session.commit()
                continue
            if signal.llm_sentiment is None:
                await self._analyze(signal, self._candidate_from(signal), signal.token)
                await self.session.commit()
                if signal.status is not SignalStatus.AWAITING_CONFIRMATION:
                    continue
            await self._check_confirmation(signal, signal.token, now)
            # Dispatch may already have advanced a confirmed signal to EXECUTED.
            if signal.status in (SignalStatus.CONFIRMED, SignalStatus.EXECUTED):
                confirmed.append(signal)
        return confirmed

    async def _analyze(self, signal: SignalEvent, candidate: SignalCandidate, token: Token) -> None:
        context = await self._context(candidate, token)
        try:
            assessment: LlmAssessment = await self.analyst.assess(candidate, context)
        except AnalystUnavailable as exc:
            # Without an assessment the signal can wait but can never be confirmed.
            logger.warning("analyst unavailable for %s: %s", signal.dedupe_key, exc)
            signal.status = SignalStatus.AWAITING_CONFIRMATION
            return

        verdict = review_assessment(signal.direction, assessment, {c.id for c in context})
        signal.llm_sentiment = verdict.effective_sentiment
        signal.llm_risk_level = assessment.risk_level
        signal.llm_summary = assessment.summary
        signal.llm_citations = verdict.valid_citations
        signal.payload = {**signal.payload, "llm_model": assessment.model}
        if verdict.supports:
            signal.status = SignalStatus.AWAITING_CONFIRMATION
        else:
            signal.status = SignalStatus.REJECTED
            signal.rejection_reason = verdict.reason

    async def _context(self, candidate: SignalCandidate, token: Token) -> list[RetrievedChunk]:
        try:
            return await search_chunks(
                self.session,
                self.embedder,
                retrieval_query(candidate),
                token.id,
                self.config.context_chunks,
            )
        except EmbeddingError as exc:
            logger.warning("retrieval failed: %s", exc)
            return []

    async def _check_confirmation(
        self, signal: SignalEvent, token: Token, now: datetime
    ) -> None:
        if signal.llm_sentiment is None or signal.baseline_price is None:
            return
        try:
            snapshot = await self.market.snapshot(token)
        except MarketDataError as exc:
            logger.warning("market data unavailable for %s: %s", token.symbol, exc)
            return

        result = evaluate_confirmation(
            signal.direction,
            signal.baseline_price,
            snapshot,
            now,
            self.config.market_data_max_age,
            self.config.confirmation_mode,
        )
        signal.last_price = snapshot.price
        signal.price_move = result.directional_move
        signal.net_flow = snapshot.net_flow
        signal.composite_score = composite_score(
            signal.rule_score, signal.llm_sentiment, signal.direction, result.directional_move
        )
        if result.confirmed:
            signal.status = SignalStatus.CONFIRMED
            signal.confirmed_at = now
        await self.session.commit()
        if result.confirmed and self.on_confirmed is not None:
            await self.on_confirmed(signal)

    async def _reject(self, signal: SignalEvent, reason: str) -> None:
        signal.status = SignalStatus.REJECTED
        signal.rejection_reason = reason[:300]
        await self.session.commit()

    async def _token(self, symbol: str) -> Token | None:
        rows = await self.session.execute(
            select(Token).where(Token.symbol == symbol, Token.is_tracked.is_(True)).limit(1)
        )
        return rows.scalar_one_or_none()

    async def _by_dedupe_key(self, key: str) -> SignalEvent | None:
        rows = await self.session.execute(select(SignalEvent).where(SignalEvent.dedupe_key == key))
        return rows.scalar_one_or_none()

    @staticmethod
    def _candidate_from(signal: SignalEvent) -> SignalCandidate:
        return SignalCandidate(
            token_symbol=signal.token.symbol,
            event_type=signal.event_type,
            direction=signal.direction,
            rule_score=signal.rule_score,
            dedupe_key=signal.dedupe_key,
            title=signal.title,
            source=signal.source,
            facts=signal.payload,
        )
