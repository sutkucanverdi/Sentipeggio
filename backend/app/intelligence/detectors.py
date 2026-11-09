"""Rule-based event detectors. They decide a signal's direction; the LLM cannot."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.models.enums import (
    FindingSeverity,
    ProposalState,
    SignalDirection,
    SignalEventType,
)

_INSIDER_CATEGORIES = {"team", "insiders", "investors", "advisors", "core_contributors"}
_BULLISH_PROPOSALS = {"buyback", "revenue_share", "fee_switch", "token_burn"}
_CATEGORY_LABELS = {
    "team": "ekip",
    "insiders": "içeriden",
    "investors": "yatırımcı",
    "advisors": "danışman",
    "core_contributors": "çekirdek ekip",
    "community": "topluluk",
}


@dataclass(frozen=True)
class DetectorConfig:
    unlock_min_usd: Decimal = Decimal(5_000_000)
    unlock_horizon: timedelta = timedelta(hours=24)
    dao_min_approval: Decimal = Decimal("0.90")
    whale_min_usd: Decimal = Decimal(2_000_000)


@dataclass(frozen=True, kw_only=True)
class RawEvent:
    token_symbol: str
    source: str
    observed_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    # Price just before the event, when the source knows it.
    reference_price: Decimal | None = None


@dataclass(frozen=True, kw_only=True)
class UnlockEvent(RawEvent):
    unlock_at: datetime
    value_usd: Decimal
    category: str
    market_cap_usd: Decimal | None = None
    exchange_transfer_usd: Decimal = Decimal(0)


@dataclass(frozen=True, kw_only=True)
class DaoEvent(RawEvent):
    proposal_id: str
    title: str
    state: ProposalState
    approval_ratio: Decimal
    category: str
    quorum_met: bool = True


@dataclass(frozen=True, kw_only=True)
class TransferEvent(RawEvent):
    tx_hash: str
    value_usd: Decimal
    to_exchange: bool = False
    from_exchange: bool = False
    is_treasury: bool = False


@dataclass(frozen=True, kw_only=True)
class AuditEvent(RawEvent):
    finding_id: str
    auditor: str
    severity: FindingSeverity
    title: str
    is_resolved: bool = False


@dataclass(frozen=True, slots=True)
class SignalCandidate:
    token_symbol: str
    event_type: SignalEventType
    direction: SignalDirection
    rule_score: int
    dedupe_key: str
    title: str
    source: str
    facts: dict


def _usd(value: Decimal) -> str:
    return f"${value / 1_000_000:,.1f}M"


def detect_unlock(event: UnlockEvent, config: DetectorConfig) -> SignalCandidate | None:
    until_unlock = event.unlock_at - event.observed_at
    if event.value_usd < config.unlock_min_usd:
        return None
    if until_unlock > config.unlock_horizon or until_unlock < -timedelta(hours=6):
        return None

    insider = event.category.lower() in _INSIDER_CATEGORIES
    moved_to_exchange = event.exchange_transfer_usd > 0
    # An unlock alone is public and usually priced in. Tokens reaching an exchange is the
    # behaviour that makes it tradable.
    actionable = insider and moved_to_exchange
    direction = SignalDirection.SHORT if actionable else SignalDirection.NEUTRAL

    score = 35
    if moved_to_exchange:
        score += 25
    if insider:
        score += 10
    if until_unlock <= timedelta(hours=2):
        score += 10
    if event.market_cap_usd:
        score += min(20, int(event.value_usd / event.market_cap_usd * 400))

    category = _CATEGORY_LABELS.get(event.category.lower(), event.category)
    title = f"{event.token_symbol}: {_usd(event.value_usd)} {category} kilit açılımı"
    if moved_to_exchange:
        title += f", {_usd(event.exchange_transfer_usd)} borsaya aktarıldı"
    return SignalCandidate(
        token_symbol=event.token_symbol,
        event_type=SignalEventType.TOKEN_UNLOCK,
        direction=direction,
        rule_score=min(score, 100),
        dedupe_key=(
            f"unlock:{event.token_symbol}:{int(event.unlock_at.timestamp())}"
            f":{event.category}:{direction.value}"
        ),
        title=title,
        source=event.source,
        facts={
            "unlock_at": event.unlock_at.isoformat(),
            "value_usd": str(event.value_usd),
            "category": event.category,
            "exchange_transfer_usd": str(event.exchange_transfer_usd),
            "market_cap_usd": str(event.market_cap_usd) if event.market_cap_usd else None,
        },
    )


def detect_dao(event: DaoEvent, config: DetectorConfig) -> SignalCandidate | None:
    if event.state is not ProposalState.PASSED or not event.quorum_met:
        return None
    bullish = (
        event.category in _BULLISH_PROPOSALS and event.approval_ratio >= config.dao_min_approval
    )
    direction = SignalDirection.LONG if bullish else SignalDirection.NEUTRAL
    score = 40
    if event.category in _BULLISH_PROPOSALS:
        score += 30
    score += min(30, int((event.approval_ratio - Decimal("0.5")) * 60))
    return SignalCandidate(
        token_symbol=event.token_symbol,
        event_type=SignalEventType.DAO_PROPOSAL,
        direction=direction,
        rule_score=min(max(score, 0), 100),
        dedupe_key=f"dao:{event.proposal_id}",
        title=(
            f"{event.token_symbol}: önerge %{event.approval_ratio * 100:.0f} ile kabul edildi: "
            f"{event.title}"
        ),
        source=event.source,
        facts={
            "proposal_id": event.proposal_id,
            "approval_ratio": str(event.approval_ratio),
            "category": event.category,
            "proposal_title": event.title,
        },
    )


def detect_transfer(event: TransferEvent, config: DetectorConfig) -> SignalCandidate | None:
    if event.value_usd < config.whale_min_usd or event.to_exchange == event.from_exchange:
        return None
    direction = SignalDirection.SHORT if event.to_exchange else SignalDirection.LONG
    score = 45 + min(25, int(event.value_usd / Decimal(1_000_000)))
    if event.is_treasury and event.to_exchange:
        score += 15
    kind = "Hazine" if event.is_treasury else "Balina"
    route = "borsaya aktardı" if event.to_exchange else "borsadan çekti"
    return SignalCandidate(
        token_symbol=event.token_symbol,
        event_type=(
            SignalEventType.TREASURY_MOVE if event.is_treasury else SignalEventType.WHALE_TRANSFER
        ),
        direction=direction,
        rule_score=min(score, 100),
        dedupe_key=f"transfer:{event.tx_hash}",
        title=f"{event.token_symbol}: {kind} {_usd(event.value_usd)} {route}",
        source=event.source,
        facts={
            "tx_hash": event.tx_hash,
            "value_usd": str(event.value_usd),
            "to_exchange": event.to_exchange,
            "is_treasury": event.is_treasury,
        },
    )


def detect_audit(event: AuditEvent, _config: DetectorConfig) -> SignalCandidate | None:
    if event.is_resolved or event.severity not in (FindingSeverity.HIGH, FindingSeverity.CRITICAL):
        return None
    critical = event.severity is FindingSeverity.CRITICAL
    severity_label = "kritik" if critical else "yüksek"
    return SignalCandidate(
        token_symbol=event.token_symbol,
        event_type=SignalEventType.AUDIT_FINDING,
        direction=SignalDirection.SHORT if critical else SignalDirection.NEUTRAL,
        rule_score=75 if critical else 50,
        dedupe_key=f"audit:{event.finding_id}",
        title=f"{event.token_symbol}: çözülmemiş {severity_label} bulgu: {event.title}",
        source=event.source,
        facts={
            "auditor": event.auditor,
            "severity": event.severity.value,
            "finding_title": event.title,
        },
    )


def detect(event: RawEvent, config: DetectorConfig | None = None) -> SignalCandidate | None:
    config = config or DetectorConfig()
    if isinstance(event, UnlockEvent):
        return detect_unlock(event, config)
    if isinstance(event, DaoEvent):
        return detect_dao(event, config)
    if isinstance(event, TransferEvent):
        return detect_transfer(event, config)
    if isinstance(event, AuditEvent):
        return detect_audit(event, config)
    raise TypeError(f"unsupported event: {type(event).__name__}")
