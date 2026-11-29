from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin
from app.db.types import Money, UTCDateTime


class PriceAlert(IdMixin, TimestampMixin, Base):
    """ "Tell me when BTC goes below 55,000": fires once, then switches itself off."""

    __tablename__ = "price_alerts"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    # "above" or "below"
    direction: Mapped[str] = mapped_column(String(8))
    price: Mapped[Decimal] = mapped_column(Money())
    note: Mapped[str] = mapped_column(String(140), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    triggered_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    triggered_price: Mapped[Decimal | None] = mapped_column(Money(), nullable=True)
    # How many channels the alert reached; 0 means it is shown only in the panel.
    delivered: Mapped[int | None] = mapped_column(nullable=True)
