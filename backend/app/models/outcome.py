from datetime import datetime
from decimal import Decimal

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin
from app.db.types import Money, UTCDateTime


class NewsOutcome(IdMixin, TimestampMixin, Base):
    """What the real price did after a headline the news bot could have traded.

    One row per article that passed the bot's own rules. ``entry_at`` is the moment the
    bot could first act (the analysis time); the prices are the real market's at that
    moment and 1, 4 and 24 hours later. The headline's details are copied, so the record
    outlives the article itself.

    status: "open" (waiting for a later price), "done" (all three known) or "expired"
    (the prices could no longer be fetched).
    """

    __tablename__ = "news_outcomes"

    article_id: Mapped[str | None] = mapped_column(
        ForeignKey("news_articles.id", ondelete="SET NULL"), nullable=True, unique=True
    )
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    direction: Mapped[str] = mapped_column(String(8))  # "long" or "short"
    impact: Mapped[int] = mapped_column(Integer, index=True)
    title: Mapped[str] = mapped_column(String(300))
    source: Mapped[str] = mapped_column(String(80))
    entry_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    entry_price: Mapped[Decimal | None] = mapped_column(Money(), nullable=True)
    price_1h: Mapped[Decimal | None] = mapped_column(Money(), nullable=True)
    price_4h: Mapped[Decimal | None] = mapped_column(Money(), nullable=True)
    price_24h: Mapped[Decimal | None] = mapped_column(Money(), nullable=True)
    status: Mapped[str] = mapped_column(String(8), default="open", index=True)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
