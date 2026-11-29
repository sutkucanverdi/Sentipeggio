from datetime import datetime
from decimal import Decimal

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin
from app.db.types import Money, UTCDateTime


class BotDecision(IdMixin, TimestampMixin, Base):
    """What the news bot decided for one user and one article, and what happened next.

    status: "skipped" (no trade, reason says why), "awaiting_approval", "approved",
    "rejected" (by the user), "expired" (approval came too late), "executed",
    "blocked" (the risk engine or venue refused) or "failed" (an error).
    """

    __tablename__ = "bot_decisions"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    article_id: Mapped[str | None] = mapped_column(
        ForeignKey("news_articles.id", ondelete="SET NULL"), nullable=True, index=True
    )
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    # "long", "short" or "none"
    direction: Mapped[str] = mapped_column(String(8))
    leverage: Mapped[int] = mapped_column(Integer, default=1)
    confidence: Mapped[int] = mapped_column(Integer, default=0)  # 0-100
    margin_usd: Mapped[Decimal | None] = mapped_column(Money(), nullable=True)
    reasoning_tr: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), index=True)
    reason: Mapped[str] = mapped_column(String(300), default="")
    position_id: Mapped[str | None] = mapped_column(
        ForeignKey("positions.id", ondelete="SET NULL"), nullable=True
    )
    model: Mapped[str] = mapped_column(String(64), default="")
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class BotReport(IdMixin, TimestampMixin, Base):
    """A plain-Turkish summary of what the bot did over a period."""

    __tablename__ = "bot_reports"

    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    period_start: Mapped[datetime] = mapped_column(UTCDateTime())
    period_end: Mapped[datetime] = mapped_column(UTCDateTime())
    body_tr: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(String(64), default="")
