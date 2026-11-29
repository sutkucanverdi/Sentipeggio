from datetime import datetime

from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin
from app.db.types import JsonColumn, UTCDateTime


class NewsArticle(IdMixin, TimestampMixin, Base):
    """One real headline from a public source, and what the analyst made of it."""

    __tablename__ = "news_articles"

    # sha256 of the normalised title; the same story from two feeds is stored once.
    dedupe_key: Mapped[str] = mapped_column(String(64), unique=True)
    source: Mapped[str] = mapped_column(String(80))  # e.g. "coindesk.com", "binance"
    title: Mapped[str] = mapped_column(String(300))
    url: Mapped[str | None] = mapped_column(String(800), nullable=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True, index=True)
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    # Coin symbols the article is about, e.g. ["BTC", "ETH"]; empty when general.
    coins: Mapped[list] = mapped_column(JsonColumn, default=list)

    # Filled in by the analyst; analyzed_at is None until then.
    analyzed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True, index=True)
    impact: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 0-100
    # "long", "short" or "neutral": which way the article should push its main coin.
    direction: Mapped[str | None] = mapped_column(String(8), nullable=True)
    main_coin: Mapped[str | None] = mapped_column(String(32), nullable=True)
    summary_tr: Mapped[str] = mapped_column(Text, default="")
    analysis_model: Mapped[str] = mapped_column(String(64), default="")
