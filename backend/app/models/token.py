from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import get_settings
from app.db.base import Base, IdMixin, TimestampMixin
from app.db.types import EmbeddingVector, JsonColumn, Money, UTCDateTime, enum_column
from app.models.enums import DocumentSourceType, FindingSeverity, ProposalState


class Token(IdMixin, TimestampMixin, Base):
    __tablename__ = "tokens"
    __table_args__ = (UniqueConstraint("symbol", "chain", name="symbol_chain"),)

    symbol: Mapped[str] = mapped_column(String(32), index=True)
    name: Mapped[str] = mapped_column(String(120))
    chain: Mapped[str] = mapped_column(String(32), default="arbitrum")
    contract_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    coingecko_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    defillama_slug: Mapped[str | None] = mapped_column(String(120), nullable=True)
    snapshot_space: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # Perpetual market in ccxt notation, e.g. "ARB/USDT:USDT".
    cex_symbol: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dex_pair_address: Mapped[str | None] = mapped_column(String(42), nullable=True)
    dex_quote_address: Mapped[str | None] = mapped_column(String(42), nullable=True)
    circulating_supply: Mapped[Decimal | None] = mapped_column(Money(), nullable=True)
    market_cap_usd: Mapped[Decimal | None] = mapped_column(Money(), nullable=True)
    price_usd: Mapped[Decimal | None] = mapped_column(Money(), nullable=True)
    is_tracked: Mapped[bool] = mapped_column(Boolean, default=True)


class TokenUnlock(IdMixin, TimestampMixin, Base):
    __tablename__ = "token_unlocks"
    __table_args__ = (
        UniqueConstraint("token_id", "unlock_at", "category", name="token_time_category"),
    )

    token_id: Mapped[str] = mapped_column(ForeignKey("tokens.id", ondelete="CASCADE"), index=True)
    unlock_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
    category: Mapped[str] = mapped_column(String(32))
    amount_tokens: Mapped[Decimal] = mapped_column(Money())
    value_usd: Mapped[Decimal] = mapped_column(Money())
    source: Mapped[str] = mapped_column(String(64), default="defillama")


class DaoProposal(IdMixin, TimestampMixin, Base):
    __tablename__ = "dao_proposals"

    token_id: Mapped[str] = mapped_column(ForeignKey("tokens.id", ondelete="CASCADE"), index=True)
    external_id: Mapped[str] = mapped_column(String(128), unique=True)
    title: Mapped[str] = mapped_column(String(300))
    summary: Mapped[str] = mapped_column(Text, default="")
    state: Mapped[ProposalState] = mapped_column(enum_column(ProposalState))
    category: Mapped[str] = mapped_column(String(32), default="other")
    approval_ratio: Mapped[Decimal] = mapped_column(Money(), default=Decimal(0))
    total_votes: Mapped[Decimal] = mapped_column(Money(), default=Decimal(0))
    ends_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    url: Mapped[str | None] = mapped_column(String(500), nullable=True)


class AuditFinding(IdMixin, TimestampMixin, Base):
    __tablename__ = "audit_findings"

    token_id: Mapped[str] = mapped_column(ForeignKey("tokens.id", ondelete="CASCADE"), index=True)
    auditor: Mapped[str] = mapped_column(String(80))
    severity: Mapped[FindingSeverity] = mapped_column(enum_column(FindingSeverity), index=True)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    is_resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    report_url: Mapped[str | None] = mapped_column(String(500), nullable=True)


class DocumentChunk(IdMixin, TimestampMixin, Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint(
            "document_hash", "embedding_model", "chunk_index", name="document_position"
        ),
        Index(
            "ix_document_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ).ddl_if(dialect="postgresql"),
    )

    token_id: Mapped[str | None] = mapped_column(
        ForeignKey("tokens.id", ondelete="CASCADE"), index=True, nullable=True
    )
    source_type: Mapped[DocumentSourceType] = mapped_column(enum_column(DocumentSourceType))
    source_uri: Mapped[str] = mapped_column(String(1000))
    title: Mapped[str] = mapped_column(String(300), default="")
    document_hash: Mapped[str] = mapped_column(String(64), index=True)
    chunk_index: Mapped[int] = mapped_column(Integer)
    # Vectors from different models are not comparable, so search stays within one model.
    embedding_model: Mapped[str] = mapped_column(String(80), index=True)
    content: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(EmbeddingVector(get_settings().embedding_dim))
    meta: Mapped[dict] = mapped_column(JsonColumn, default=dict)
