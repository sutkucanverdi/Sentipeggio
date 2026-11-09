from enum import StrEnum


class Exchange(StrEnum):
    BINANCE = "binance"
    BYBIT = "bybit"
    OKX = "okx"
    GATE = "gate"


class SignalEventType(StrEnum):
    TOKEN_UNLOCK = "token_unlock"  # noqa: S105
    DAO_PROPOSAL = "dao_proposal"
    AUDIT_FINDING = "audit_finding"
    WHALE_TRANSFER = "whale_transfer"
    TREASURY_MOVE = "treasury_move"
    LIQUIDITY_CHANGE = "liquidity_change"


class SignalDirection(StrEnum):
    LONG = "long"
    SHORT = "short"
    NEUTRAL = "neutral"


class SignalStatus(StrEnum):
    DETECTED = "detected"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    CONFIRMED = "confirmed"
    EXECUTED = "executed"
    REJECTED = "rejected"
    EXPIRED = "expired"


class RiskLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class DocumentSourceType(StrEnum):
    AUDIT = "audit"
    GITBOOK = "gitbook"
    WHITEPAPER = "whitepaper"
    GOVERNANCE = "governance"
    NEWS = "news"


class ProposalState(StrEnum):
    ACTIVE = "active"
    PASSED = "passed"
    REJECTED = "rejected"
    CLOSED = "closed"


class FindingSeverity(StrEnum):
    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class VenueType(StrEnum):
    CEX = "cex"
    DEX = "dex"


class OrderSide(StrEnum):
    BUY = "buy"
    SELL = "sell"


class OrderRole(StrEnum):
    ENTRY = "entry"
    STOP_LOSS = "stop_loss"
    TAKE_PROFIT = "take_profit"
    CLOSE = "close"


class OrderType(StrEnum):
    MARKET = "market"
    LIMIT = "limit"
    SWAP = "swap"


class OrderStatus(StrEnum):
    PENDING = "pending"
    OPEN = "open"
    FILLED = "filled"
    PARTIALLY_FILLED = "partially_filled"
    CANCELED = "canceled"
    REJECTED = "rejected"
    FAILED = "failed"


class PositionStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"


class NotificationKind(StrEnum):
    WEBHOOK = "webhook"
    TELEGRAM = "telegram"
