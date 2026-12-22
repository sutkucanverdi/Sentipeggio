"""Request and response models. Secrets are accepted but never returned."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, model_validator

from app.core.constants import (
    HARD_MAX_CAPITAL_PER_TRADE,
    HARD_MAX_DEX_POOL_SHARE,
    HARD_MAX_LEVERAGE,
)
from app.models.enums import (
    Exchange,
    FindingSeverity,
    NotificationKind,
    OrderRole,
    OrderSide,
    OrderStatus,
    OrderType,
    PositionStatus,
    ProposalState,
    RiskLevel,
    SignalDirection,
    SignalEventType,
    SignalStatus,
    VenueType,
)


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Credentials(BaseModel):
    email: EmailStr
    password: SecretStr = Field(min_length=10, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105


class UserOut(ORMModel):
    id: str
    email: str
    created_at: datetime


class SystemInfo(BaseModel):
    execution_mode: str
    llm_provider: str
    # Real-money keys ("live") work only while the server sets LIVE_TRADING_ENABLED=true.
    live_trading_enabled: bool = False
    # Kept for older clients; always equal to live_trading_enabled.
    live_trading_available: bool = False
    # BTC, ETH and SOL prices come from the real market (keyless, read-only).
    real_prices: bool = False


class SignalOut(ORMModel):
    id: str
    token_symbol: str
    event_type: SignalEventType
    direction: SignalDirection
    status: SignalStatus
    source: str
    title: str
    payload: dict
    rule_score: int
    llm_sentiment: int | None
    llm_risk_level: RiskLevel | None
    llm_summary: str | None
    composite_score: int
    baseline_price: Decimal | None
    last_price: Decimal | None
    price_move: Decimal | None
    confirmed_at: datetime | None
    expires_at: datetime | None
    rejection_reason: str | None
    created_at: datetime
    updated_at: datetime


class TokenOut(ORMModel):
    id: str
    symbol: str
    name: str
    chain: str
    cex_symbol: str | None
    price_usd: Decimal | None
    market_cap_usd: Decimal | None
    circulating_supply: Decimal | None


class UnlockOut(ORMModel):
    id: str
    unlock_at: datetime
    category: str
    amount_tokens: Decimal
    value_usd: Decimal


class ProposalOut(ORMModel):
    id: str
    title: str
    summary: str
    state: ProposalState
    category: str
    approval_ratio: Decimal
    ends_at: datetime | None
    url: str | None


class FindingOut(ORMModel):
    id: str
    auditor: str
    severity: FindingSeverity
    title: str
    description: str
    is_resolved: bool
    report_url: str | None


class RiskFactor(BaseModel):
    label: str
    points: int


class DueDiligenceOut(BaseModel):
    token: TokenOut
    risk_score: int
    risk_factors: list[RiskFactor]
    unlocks: list[UnlockOut]
    proposals: list[ProposalOut]
    findings: list[FindingOut]
    recent_signals: list[SignalOut]
    document_count: int


class TextDocumentIn(BaseModel):
    title: str = Field(max_length=300)
    text: str = Field(min_length=1, max_length=2_000_000)
    source_type: Literal["audit", "gitbook", "whitepaper", "governance", "news"] = "gitbook"


class UrlDocumentIn(BaseModel):
    title: str = Field(max_length=300)
    url: str = Field(max_length=1000)
    source_type: Literal["audit", "gitbook", "whitepaper", "governance", "news"] = "gitbook"


class IngestResult(BaseModel):
    chunks_added: int


class SearchHit(BaseModel):
    id: str
    title: str
    source_uri: str
    content: str
    score: float


class ExchangeKeyIn(BaseModel):
    exchange: Exchange
    label: str = Field(default="default", min_length=1, max_length=80)
    api_key: SecretStr = Field(min_length=4, max_length=256)
    api_secret: SecretStr = Field(min_length=4, max_length=256)
    passphrase: SecretStr | None = Field(default=None, max_length=256)
    # "testnet": the venue's test environment, play money. "live": real money.
    environment: Literal["testnet", "live"] = "testnet"


class ExchangeKeyOut(ORMModel):
    id: str
    exchange: Exchange
    environment: Literal["testnet", "live"]
    label: str
    key_preview: str
    permissions: dict
    validated_at: datetime | None
    is_active: bool


class AccountPositionOut(BaseModel):
    symbol: str
    # False: it exists on the exchange but the app did not open it and does not manage it.
    tracked: bool = True
    side: str | None
    contracts: Decimal
    entry_price: Decimal | None
    unrealized_pnl: Decimal | None


class ExchangeAccountOut(BaseModel):
    exchange: Exchange
    environment: Literal["testnet", "live"]
    equity_usdt: Decimal
    available_usdt: Decimal
    positions: list[AccountPositionOut]
    checked_at: datetime


class VenuePositionIn(BaseModel):
    symbol: str = Field(min_length=1, max_length=64)


class DexWalletIn(BaseModel):
    label: str = Field(default="default", min_length=1, max_length=80)
    chain_id: int
    router_address: str = Field(min_length=42, max_length=42)
    # Leave empty to have a fresh burner wallet generated.
    private_key: SecretStr | None = None
    max_slippage_bps: int = Field(default=100, gt=0, le=500)
    max_gas_gwei: Decimal = Field(default=Decimal(50), gt=0, le=2000)


class DexWalletOut(ORMModel):
    id: str
    label: str
    chain_id: int
    address: str
    router_address: str
    max_slippage_bps: int
    max_gas_gwei: Decimal
    is_active: bool


class RiskProfileOut(ORMModel):
    auto_trade_enabled: bool
    kill_switch_active: bool
    kill_switch_at: datetime | None
    max_capital_per_trade: Decimal
    max_leverage: int
    stop_loss_pct: Decimal
    tp1_pct: Decimal
    tp2_pct: Decimal
    tp1_fraction: Decimal
    trailing_stop_pct: Decimal | None
    max_slippage_bps: int
    daily_loss_limit_pct: Decimal
    max_open_positions: int
    min_signal_score: int
    dex_max_pool_share: Decimal


class RiskProfileIn(BaseModel):
    auto_trade_enabled: bool
    max_capital_per_trade: Decimal = Field(gt=0, le=HARD_MAX_CAPITAL_PER_TRADE)
    max_leverage: int = Field(ge=1, le=HARD_MAX_LEVERAGE)
    stop_loss_pct: Decimal = Field(gt=0, le=Decimal("0.25"))
    tp1_pct: Decimal = Field(gt=0, le=1)
    tp2_pct: Decimal = Field(gt=0, le=2)
    tp1_fraction: Decimal = Field(gt=0, lt=1)
    trailing_stop_pct: Decimal | None = Field(default=None, gt=0, le=Decimal("0.25"))
    max_slippage_bps: int = Field(gt=0, le=500)
    daily_loss_limit_pct: Decimal = Field(gt=0, le=Decimal("0.5"))
    max_open_positions: int = Field(ge=1, le=50)
    min_signal_score: int = Field(ge=0, le=100)
    dex_max_pool_share: Decimal = Field(gt=0, le=HARD_MAX_DEX_POOL_SHARE)

    @model_validator(mode="after")
    def _ordered_targets(self) -> "RiskProfileIn":
        if self.tp1_pct >= self.tp2_pct:
            raise ValueError("TP1 must be below TP2")
        return self


class KillSwitchIn(BaseModel):
    active: bool


class KillSwitchOut(BaseModel):
    kill_switch_active: bool
    closed: list[str] = []
    failed: list[str] = []


class SimulationIn(BaseModel):
    starting_equity: float = Field(default=10_000, gt=0, le=1e12)
    tp1_probability: float = Field(default=0.5, ge=0, le=1)
    tp2_given_tp1_probability: float = Field(default=0.4, ge=0, le=1)
    leverage: int = Field(default=2, ge=1, le=HARD_MAX_LEVERAGE)
    trades: int = Field(default=200, ge=1, le=1000)
    paths: int = Field(default=2000, ge=10, le=5000)
    seed: int | None = None


class OrderOut(ORMModel):
    id: str
    symbol: str
    venue_type: VenueType
    venue: str
    execution_mode: str
    side: OrderSide
    role: OrderRole
    order_type: OrderType
    status: OrderStatus
    amount: Decimal
    price: Decimal | None
    trigger_price: Decimal | None
    filled_amount: Decimal
    avg_fill_price: Decimal | None
    tx_hash: str | None
    error: str | None
    position_id: str | None
    created_at: datetime
    updated_at: datetime


class PositionOut(ORMModel):
    id: str
    signal_id: str | None
    symbol: str
    venue_type: VenueType
    venue: str
    direction: SignalDirection
    status: PositionStatus
    entry_price: Decimal
    amount: Decimal
    remaining_amount: Decimal
    leverage: int
    margin_usd: Decimal
    stop_price: Decimal
    tp1_price: Decimal | None
    tp2_price: Decimal | None
    tp1_filled: bool
    realized_pnl_usd: Decimal
    fees_usd: Decimal
    close_reason: str | None
    opened_at: datetime
    closed_at: datetime | None


class PnlPoint(BaseModel):
    time: datetime
    cumulative_pnl: Decimal


class PnlSummary(BaseModel):
    total_realized_usd: Decimal
    total_fees_usd: Decimal
    closed_trades: int
    wins: int
    losses: int
    win_rate: float
    average_win_usd: Decimal
    average_loss_usd: Decimal
    profit_factor: float | None
    max_drawdown_usd: Decimal
    open_positions: int
    curve: list[PnlPoint]


class ChannelIn(BaseModel):
    kind: NotificationKind
    label: str = Field(min_length=1, max_length=80)
    target: SecretStr = Field(min_length=1, max_length=900)


class ChannelOut(ORMModel):
    id: str
    kind: NotificationKind
    label: str
    is_active: bool


class ChannelCreated(ChannelOut):
    # Shown once, so the receiver can verify webhook signatures.
    signing_secret: str | None = None


class DemoSignalIn(BaseModel):
    scenario: Literal["unlock", "dao", "whale", "audit"]
    symbol: str = "ARB"


class TestnetReplayIn(BaseModel):
    scenario: Literal["unlock", "dao", "whale", "audit"]
    symbol: str
    # The event is dated this many hours ago; the real price since then must confirm it.
    hours: int = Field(default=24, ge=1, le=168)


class TestnetMove(BaseModel):
    symbol: str
    cex_symbol: str | None
    hours: int
    price_then: Decimal | None = None
    price_now: Decimal | None = None
    move: Decimal | None = None
    error: str | None = None


class DemoMoveIn(BaseModel):
    move_pct: Decimal = Field(default=Decimal("0.025"), ge=0, le=Decimal("0.5"))
    # False moves the market against the signal.
    with_signal: bool = True


class DemoPriceIn(BaseModel):
    symbol: str
    price: Decimal = Field(gt=0)


class ManualTradeIn(BaseModel):
    symbol: str = Field(min_length=1, max_length=20)
    direction: Literal["long", "short"]
    leverage: int = Field(default=1, ge=1, le=HARD_MAX_LEVERAGE)
    # Sent by the client per click, so a retried request cannot open a second trade.
    request_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9-]+$")
    # Optional; omitted values come from the risk profile. Distances are fractions of
    # the entry price (0.03 = 3%), so the levels follow the actual fill.
    margin_usdt: Decimal | None = Field(default=None, gt=0, le=Decimal("10000000"))
    stop_loss_pct: Decimal | None = Field(default=None, gt=0, lt=1)
    tp1_pct: Decimal | None = Field(default=None, gt=0, lt=1)
    tp2_pct: Decimal | None = Field(default=None, gt=0, lt=1)
    # Set: a limit order rests on the exchange and is bracketed when it fills.
    limit_price: Decimal | None = Field(default=None, gt=0)


class PendingEntryOut(BaseModel):
    id: str
    symbol: str
    direction: Literal["long", "short"]
    price: Decimal
    amount: Decimal
    filled_amount: Decimal
    leverage: int
    stop_loss_pct: Decimal
    tp1_pct: Decimal
    tp2_pct: Decimal
    created_at: datetime


class ManualTradeOut(BaseModel):
    status: str
    reason: str
    position: PositionOut | None = None


class CandleOut(BaseModel):
    time: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal


class CandlesOut(BaseModel):
    symbol: str
    timeframe: str
    simulated: bool
    candles: list[CandleOut]


class ClosePositionIn(BaseModel):
    """Omit the body, or send fraction 1, to close everything."""

    fraction: Decimal = Field(default=Decimal(1), gt=0, le=1)
    request_id: str = Field(
        default="full", min_length=4, max_length=64, pattern=r"^[A-Za-z0-9-]+$"
    )


class PositionMark(BaseModel):
    id: str
    last_price: Decimal | None
    unrealized_pnl_usd: Decimal | None = None
    total_pnl_usd: Decimal | None = None
    return_on_margin: Decimal | None = None
