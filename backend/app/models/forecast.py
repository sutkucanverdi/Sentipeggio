from datetime import datetime
from decimal import Decimal

from sqlalchemy import Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin
from app.db.types import Money, UTCDateTime


class Forecast(IdMixin, TimestampMixin, Base):
    """One scenario call, kept so the panel can show how often past calls came true."""

    __tablename__ = "forecasts"
    __table_args__ = (UniqueConstraint("symbol", "variant", "made_on", name="symbol_variant_day"),)

    symbol: Mapped[str] = mapped_column(String(32), index=True)
    # "price": price history only. "news": price history adjusted by the headlines.
    variant: Mapped[str] = mapped_column(String(16))
    made_on: Mapped[str] = mapped_column(String(10))  # UTC day, YYYY-MM-DD
    horizon_days: Mapped[int] = mapped_column(Integer)
    price_at: Mapped[Decimal] = mapped_column(Money())
    band_pct: Mapped[Decimal] = mapped_column(Money())
    p_up: Mapped[Decimal] = mapped_column(Money())
    p_flat: Mapped[Decimal] = mapped_column(Money())
    p_down: Mapped[Decimal] = mapped_column(Money())
    predicted: Mapped[str] = mapped_column(String(8))
    due_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    outcome: Mapped[str | None] = mapped_column(String(8), nullable=True)
    price_after: Mapped[Decimal | None] = mapped_column(Money(), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
