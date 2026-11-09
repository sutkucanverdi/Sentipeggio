"""Live check of the server's Gemini key: ``python -m app.check_gemini``."""

import asyncio
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.core.config import get_settings
from app.intelligence.analyst import AnalystUnavailable, GeminiAnalyst
from app.intelligence.detectors import UnlockEvent, detect
from app.intelligence.documents import RetrievedChunk
from app.intelligence.embeddings import EmbeddingError, GeminiEmbedder

SAMPLE_DOCUMENT = "Team tokens vest monthly after a one year cliff."


async def main() -> int:
    settings = get_settings()
    if not settings.gemini_api_key:
        print("GEMINI_API_KEY is not set in backend/.env")
        return 2

    now = datetime.now(UTC)
    candidate = detect(
        UnlockEvent(
            token_symbol="ARB",  # noqa: S106
            source="check",
            observed_at=now,
            unlock_at=now + timedelta(hours=1),
            value_usd=Decimal(20_000_000),
            category="team",
            market_cap_usd=Decimal(2_000_000_000),
            exchange_transfer_usd=Decimal(8_000_000),
        )
    )
    embedder = GeminiEmbedder(
        settings.gemini_api_key, settings.gemini_embedding_model, settings.embedding_dim
    )
    analyst = GeminiAnalyst(settings.gemini_api_key, settings.gemini_model)
    try:
        vector = await embedder.embed_query(candidate.title)
        print(f"embedding ok: {settings.gemini_embedding_model}, {len(vector)} dimensions")
        result = await analyst.assess(
            candidate, [RetrievedChunk("doc-1", SAMPLE_DOCUMENT, "sample", "check", 1.0)]
        )
    except (EmbeddingError, AnalystUnavailable) as exc:
        print(f"FAILED: {exc}")
        if "404" in str(exc):
            print(f"{settings.gemini_model} is not available to this key; change GEMINI_MODEL")
        return 1
    print(f"analysis ok: {result.model}, sentiment {result.sentiment}, risk {result.risk_level}")
    print(f"summary: {result.summary}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
