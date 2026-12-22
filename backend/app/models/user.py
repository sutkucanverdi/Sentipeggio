from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import (
    DEFAULT_DAILY_LOSS_LIMIT_PCT,
    DEFAULT_MAX_CAPITAL_PER_TRADE,
    DEFAULT_MAX_LEVERAGE,
    DEFAULT_MAX_OPEN_POSITIONS,
    DEFAULT_STOP_LOSS_PCT,
    DEFAULT_TP1_FRACTION,
    DEFAULT_TP1_PCT,
    DEFAULT_TP2_PCT,
    HARD_MAX_CAPITAL_PER_TRADE,
    HARD_MAX_DEX_POOL_SHARE,
    HARD_MAX_LEVERAGE,
)
from app.db.base import Base, IdMixin, TimestampMixin
from app.db.types import JsonColumn, Money, UTCDateTime, enum_column
from app.models.enums import NotificationKind


class User(IdMixin, TimestampMixin, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Raised on a password change; a session token carrying an older number is refused.
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    risk_profile: Mapped["RiskProfile"] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )


class RiskProfile(TimestampMixin, Base):
    """Per-user trading limits. Hard ceilings are repeated as CHECK constraints."""

    __tablename__ = "risk_profiles"
    __table_args__ = (
        CheckConstraint(
            f"CAST(max_capital_per_trade AS REAL) <= {HARD_MAX_CAPITAL_PER_TRADE}",
            name="capital_ceiling",
        ),
        CheckConstraint(f"max_leverage BETWEEN 1 AND {HARD_MAX_LEVERAGE}", name="leverage_ceiling"),
        CheckConstraint(
            f"CAST(dex_max_pool_share AS REAL) <= {HARD_MAX_DEX_POOL_SHARE}",
            name="pool_share_ceiling",
        ),
        CheckConstraint(
            "approval_mode IN ('auto', 'always', 'threshold')", name="approval_mode_values"
        ),
    )

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    auto_trade_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    kill_switch_active: Mapped[bool] = mapped_column(Boolean, default=False)
    kill_switch_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    max_capital_per_trade: Mapped[Decimal] = mapped_column(
        Money(), default=DEFAULT_MAX_CAPITAL_PER_TRADE
    )
    max_leverage: Mapped[int] = mapped_column(Integer, default=DEFAULT_MAX_LEVERAGE)
    stop_loss_pct: Mapped[Decimal] = mapped_column(Money(), default=DEFAULT_STOP_LOSS_PCT)
    tp1_pct: Mapped[Decimal] = mapped_column(Money(), default=DEFAULT_TP1_PCT)
    tp2_pct: Mapped[Decimal] = mapped_column(Money(), default=DEFAULT_TP2_PCT)
    tp1_fraction: Mapped[Decimal] = mapped_column(Money(), default=DEFAULT_TP1_FRACTION)
    trailing_stop_pct: Mapped[Decimal | None] = mapped_column(
        Money(), nullable=True, default=Decimal("0.02")
    )
    max_slippage_bps: Mapped[int] = mapped_column(Integer, default=50)
    daily_loss_limit_pct: Mapped[Decimal] = mapped_column(
        Money(), default=DEFAULT_DAILY_LOSS_LIMIT_PCT
    )
    max_open_positions: Mapped[int] = mapped_column(Integer, default=DEFAULT_MAX_OPEN_POSITIONS)
    min_signal_score: Mapped[int] = mapped_column(Integer, default=60)
    dex_max_pool_share: Mapped[Decimal] = mapped_column(Money(), default=HARD_MAX_DEX_POOL_SHARE)

    # News-driven bot. Off until the user turns it on.
    news_trading_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    # Only articles the analyst scores at least this high (0-100) can lead to a trade.
    min_news_impact: Mapped[int] = mapped_column(Integer, default=70)
    # "auto": trade without asking. "always": every trade waits for approval.
    # "threshold": ask only when margin or leverage goes above the limits below.
    approval_mode: Mapped[str] = mapped_column(String(16), default="threshold")
    approval_above_margin_usd: Mapped[Decimal] = mapped_column(Money(), default=Decimal(100))
    approval_above_leverage: Mapped[int] = mapped_column(Integer, default=3)

    user: Mapped[User] = relationship(back_populates="risk_profile")


class NotificationChannel(IdMixin, TimestampMixin, Base):
    __tablename__ = "notification_channels"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[NotificationKind] = mapped_column(enum_column(NotificationKind))
    label: Mapped[str] = mapped_column(String(80))
    # Webhook URL or Telegram chat id.
    target_enc: Mapped[str] = mapped_column(String(1024))
    # HMAC secret that receivers use to verify webhook payloads.
    signing_secret_enc: Mapped[str | None] = mapped_column(String(512), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class AuditLog(IdMixin, Base):
    """Append-only record of security- and money-relevant actions."""

    __tablename__ = "audit_logs"

    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True, nullable=True
    )
    action: Mapped[str] = mapped_column(String(64), index=True)
    detail: Mapped[dict] = mapped_column(JsonColumn, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
