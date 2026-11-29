from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin
from app.db.types import JsonColumn, Money, UTCDateTime, enum_column
from app.models.enums import (
    Exchange,
    OrderRole,
    OrderSide,
    OrderStatus,
    OrderType,
    PositionStatus,
    SignalDirection,
    VenueType,
)


class UserExchangeKey(IdMixin, TimestampMixin, Base):
    __tablename__ = "user_exchange_keys"
    __table_args__ = (
        UniqueConstraint("user_id", "exchange", "label", name="user_exchange_label"),
        # Last line of defence: no code path can persist a withdraw-enabled key.
        CheckConstraint("can_withdraw = false", name="no_withdraw_keys"),
        CheckConstraint("environment IN ('testnet', 'live')", name="key_environment"),
    )

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    exchange: Mapped[Exchange] = mapped_column(enum_column(Exchange))
    label: Mapped[str] = mapped_column(String(80), default="default")
    api_key_enc: Mapped[str] = mapped_column(String(1024))
    api_secret_enc: Mapped[str] = mapped_column(String(1024))
    passphrase_enc: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    key_fingerprint: Mapped[str] = mapped_column(String(16))
    key_preview: Mapped[str] = mapped_column(String(32))
    permissions: Mapped[dict] = mapped_column(JsonColumn, default=dict)
    can_withdraw: Mapped[bool] = mapped_column(Boolean, default=False)
    validated_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # "testnet": the venue's test environment, play money. "live": real money; accepted
    # only when the server runs with LIVE_TRADING_ENABLED=true.
    environment: Mapped[str] = mapped_column(String(8), default="testnet")


class DexWalletConfig(IdMixin, TimestampMixin, Base):
    __tablename__ = "dex_wallet_configs"
    __table_args__ = (UniqueConstraint("user_id", "chain_id", "address", name="user_chain_addr"),)

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(80), default="default")
    chain_id: Mapped[int] = mapped_column(Integer)
    address: Mapped[str] = mapped_column(String(42))
    private_key_enc: Mapped[str] = mapped_column(String(1024))
    router_address: Mapped[str] = mapped_column(String(42))
    max_slippage_bps: Mapped[int] = mapped_column(Integer, default=100)
    max_gas_gwei: Mapped[Decimal] = mapped_column(Money(), default=Decimal(50))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Position(IdMixin, TimestampMixin, Base):
    __tablename__ = "positions"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    signal_id: Mapped[str | None] = mapped_column(
        ForeignKey("signal_events.id", ondelete="SET NULL"), nullable=True, index=True
    )
    venue_type: Mapped[VenueType] = mapped_column(enum_column(VenueType))
    venue: Mapped[str] = mapped_column(String(32))
    credential_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    symbol: Mapped[str] = mapped_column(String(64), index=True)
    direction: Mapped[SignalDirection] = mapped_column(enum_column(SignalDirection))
    status: Mapped[PositionStatus] = mapped_column(
        enum_column(PositionStatus), default=PositionStatus.OPEN, index=True
    )
    entry_price: Mapped[Decimal] = mapped_column(Money())
    amount: Mapped[Decimal] = mapped_column(Money())
    remaining_amount: Mapped[Decimal] = mapped_column(Money())
    leverage: Mapped[int] = mapped_column(Integer, default=1)
    margin_usd: Mapped[Decimal] = mapped_column(Money())
    stop_price: Mapped[Decimal] = mapped_column(Money())
    # Best price seen since entry; the trailing stop follows it.
    watermark_price: Mapped[Decimal] = mapped_column(Money())
    trailing_stop_pct: Mapped[Decimal | None] = mapped_column(Money(), nullable=True)
    tp1_price: Mapped[Decimal | None] = mapped_column(Money(), nullable=True)
    tp2_price: Mapped[Decimal | None] = mapped_column(Money(), nullable=True)
    tp1_amount: Mapped[Decimal | None] = mapped_column(Money(), nullable=True)
    tp1_filled: Mapped[bool] = mapped_column(Boolean, default=False)
    # Net of commission; fees_usd shows how much of it went to fees.
    realized_pnl_usd: Mapped[Decimal] = mapped_column(Money(), default=Decimal(0))
    fees_usd: Mapped[Decimal] = mapped_column(Money(), default=Decimal(0))
    close_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    opened_at: Mapped[datetime] = mapped_column(UTCDateTime())
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True, index=True)


class TradeOrder(IdMixin, TimestampMixin, Base):
    __tablename__ = "trade_orders"

    # Same client id twice means the same order: guards against double submission.
    client_order_id: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    signal_id: Mapped[str | None] = mapped_column(
        ForeignKey("signal_events.id", ondelete="SET NULL"), nullable=True, index=True
    )
    position_id: Mapped[str | None] = mapped_column(
        ForeignKey("positions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    parent_order_id: Mapped[str | None] = mapped_column(
        ForeignKey("trade_orders.id", ondelete="SET NULL"), nullable=True
    )
    venue_type: Mapped[VenueType] = mapped_column(enum_column(VenueType))
    venue: Mapped[str] = mapped_column(String(32))
    execution_mode: Mapped[str] = mapped_column(String(16))
    symbol: Mapped[str] = mapped_column(String(64), index=True)
    side: Mapped[OrderSide] = mapped_column(enum_column(OrderSide))
    role: Mapped[OrderRole] = mapped_column(enum_column(OrderRole))
    order_type: Mapped[OrderType] = mapped_column(enum_column(OrderType))
    status: Mapped[OrderStatus] = mapped_column(
        enum_column(OrderStatus), default=OrderStatus.PENDING, index=True
    )
    amount: Mapped[Decimal] = mapped_column(Money())
    price: Mapped[Decimal | None] = mapped_column(Money(), nullable=True)
    trigger_price: Mapped[Decimal | None] = mapped_column(Money(), nullable=True)
    filled_amount: Mapped[Decimal] = mapped_column(Money(), default=Decimal(0))
    avg_fill_price: Mapped[Decimal | None] = mapped_column(Money(), nullable=True)
    external_order_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    tx_hash: Mapped[str | None] = mapped_column(String(66), nullable=True)
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    meta: Mapped[dict] = mapped_column(JsonColumn, default=dict)
