"""The hybrid gates that stand between an LLM opinion and an order."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from app.core.config import ConfirmationMode
from app.core.constants import MIN_CONFIRMATION_MOVE
from app.intelligence.analyst import LlmAssessment
from app.models.enums import RiskLevel, SignalDirection

MIN_LLM_CONVICTION = 25


@dataclass(frozen=True, slots=True)
class MarketSnapshot:
    price: Decimal
    observed_at: datetime
    volume_24h: Decimal | None = None
    # (taker buys - taker sells) / total, from -1 to 1. None when the feed has no flow data.
    net_flow: Decimal | None = None


@dataclass(frozen=True, slots=True)
class ConfirmationResult:
    confirmed: bool
    directional_move: Decimal
    reason: str


def evaluate_confirmation(
    direction: SignalDirection,
    baseline_price: Decimal,
    snapshot: MarketSnapshot,
    now: datetime,
    max_age: timedelta,
    mode: ConfirmationMode = ConfirmationMode.PRICE_REQUIRED,
    threshold: Decimal = MIN_CONFIRMATION_MOVE,
) -> ConfirmationResult:
    """Require a real market reaction in the signal's direction.

    ``threshold`` can be raised but never lowered below the 2% rule.
    """
    threshold = max(threshold, MIN_CONFIRMATION_MOVE)
    if direction is SignalDirection.NEUTRAL:
        return ConfirmationResult(False, Decimal(0), "neutral signal")
    if baseline_price <= 0 or snapshot.price <= 0:
        return ConfirmationResult(False, Decimal(0), "invalid price data")

    sign = 1 if direction is SignalDirection.LONG else -1
    move = (snapshot.price - baseline_price) / baseline_price * sign
    if now - snapshot.observed_at > max_age:
        return ConfirmationResult(False, move, "market data is stale")

    flow = None if snapshot.net_flow is None else snapshot.net_flow * sign
    price_ok = move >= threshold
    flow_ok = flow is not None and flow >= threshold

    if mode is ConfirmationMode.PRICE_REQUIRED:
        if not price_ok:
            return ConfirmationResult(False, move, "price has not confirmed yet")
        if flow is not None and flow < 0:
            return ConfirmationResult(False, move, "net flow contradicts the price move")
        return ConfirmationResult(True, move, "price confirmed")

    if move < 0 and not price_ok and (flow is None or flow < threshold):
        return ConfirmationResult(False, move, "market is moving against the signal")
    if price_ok or (flow_ok and move >= 0):
        return ConfirmationResult(True, move, "price or flow confirmed")
    return ConfirmationResult(False, move, "no confirmation yet")


@dataclass(frozen=True, slots=True)
class LlmVerdict:
    supports: bool
    effective_sentiment: int
    valid_citations: list[str]
    reason: str


def review_assessment(
    direction: SignalDirection, assessment: LlmAssessment, context_ids: set[str]
) -> LlmVerdict:
    """Check the LLM's output against what it was actually given.

    A citation to a document it never received is treated as hallucination and halves
    its conviction; claiming nothing while evidence was available counts the same.
    """
    valid = [cid for cid in assessment.cited_chunk_ids if cid in context_ids]
    invented = len(valid) != len(assessment.cited_chunk_ids)
    uncited = bool(context_ids) and not valid
    sentiment = assessment.sentiment // 2 if invented or uncited else assessment.sentiment

    sign = {SignalDirection.LONG: 1, SignalDirection.SHORT: -1}.get(direction, 0)
    conviction = sentiment * sign
    if sign == 0:
        return LlmVerdict(False, sentiment, valid, "neutral signal")
    if direction is SignalDirection.LONG and assessment.risk_level is RiskLevel.CRITICAL:
        return LlmVerdict(False, sentiment, valid, "llm flags critical risk on a long")
    if conviction < MIN_LLM_CONVICTION:
        note = "hallucinated citation" if invented else "llm does not support the direction"
        return LlmVerdict(False, sentiment, valid, note)
    return LlmVerdict(True, sentiment, valid, "supported")


def composite_score(
    rule_score: int, sentiment: int, direction: SignalDirection, directional_move: Decimal
) -> int:
    """Weighted 0-100: rules 40%, LLM conviction 40%, market reaction 20%."""
    sign = {SignalDirection.LONG: 1, SignalDirection.SHORT: -1}.get(direction, 0)
    conviction = max(0, sentiment * sign)
    reaction = max(0.0, min(100.0, float(directional_move) / 0.05 * 100))
    return round(0.4 * rule_score + 0.4 * conviction + 0.2 * reaction)
