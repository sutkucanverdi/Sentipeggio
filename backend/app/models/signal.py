from datetime import datetime
from decimal import Decimal

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, IdMixin, TimestampMixin
from app.db.types import JsonColumn, Money, UTCDateTime, enum_column
from app.models.enums import RiskLevel, SignalDirection, SignalEventType, SignalStatus
from app.models.token import Token


class SignalEvent(IdMixin, TimestampMixin, Base):
    __tablename__ = "signal_events"

    # Stable key per real-world event, so re-polling a source cannot create a second signal.
    dedupe_key: Mapped[str] = mapped_column(String(160), unique=True)
    token_id: Mapped[str] = mapped_column(ForeignKey("tokens.id", ondelete="CASCADE"), index=True)
    event_type: Mapped[SignalEventType] = mapped_column(enum_column(SignalEventType), index=True)
    direction: Mapped[SignalDirection] = mapped_column(enum_column(SignalDirection))
    status: Mapped[SignalStatus] = mapped_column(
        enum_column(SignalStatus), default=SignalStatus.DETECTED, index=True
    )
    source: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(300))
    payload: Mapped[dict] = mapped_column(JsonColumn, default=dict)

    rule_score: Mapped[int] = mapped_column(Integer, default=0)
    llm_sentiment: Mapped[int | None] = mapped_column(Integer, nullable=True)
    llm_risk_level: Mapped[RiskLevel | None] = mapped_column(
        enum_column(RiskLevel), nullable=True
    )
    llm_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    llm_citations: Mapped[list] = mapped_column(JsonColumn, default=list)
    composite_score: Mapped[int] = mapped_column(Integer, default=0)

    baseline_price: Mapped[Decimal | None] = mapped_column(Money(), nullable=True)
    last_price: Mapped[Decimal | None] = mapped_column(Money(), nullable=True)
    price_move: Mapped[Decimal | None] = mapped_column(Money(), nullable=True)
    net_flow: Mapped[Decimal | None] = mapped_column(Money(), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True, index=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)

    token: Mapped[Token] = relationship(lazy="joined")
