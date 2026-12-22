"""Ask a question about a token and get an answer grounded in its documents."""

import logging

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.deps import CurrentUser, SessionDep, SlidingWindowLimiter
from app.intelligence.embeddings import EmbeddingError
from app.intelligence.qa import AnswererUnavailable, answer_question
from app.models import DocumentChunk, Token
from app.services.runtime import get_answerer, get_embedder

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1")

SNIPPET_CHARS = 240
# Each question costs an embedding and an answer call on the server owner's Gemini key.
ask_limiter = SlidingWindowLimiter(limit=30, window_seconds=3600)
# Chunks are searchable only with the embedding model they were stored with.
STALE_DOCUMENTS_MESSAGE = (
    "Bu token için belge var, ancak farklı bir yapay zekâ ayarıyla eklenmiş ve şu an "
    "aranamıyor. Belgeyi yeniden ekleyin, sonra sorunuzu tekrar sorun."
)


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)


class Citation(BaseModel):
    id: str
    title: str
    source_uri: str
    snippet: str
    score: float


class AskResponse(BaseModel):
    answer: str
    answerable: bool
    grounded: bool
    model: str
    citations: list[Citation]
    documents_searched: int


def _snippet(content: str) -> str:
    text = " ".join(content.split())
    return text if len(text) <= SNIPPET_CHARS else f"{text[:SNIPPET_CHARS].rstrip()}…"


@router.post("/tokens/{symbol}/ask", response_model=AskResponse)
async def ask_documents(
    symbol: str, body: AskRequest, session: SessionDep, user: CurrentUser
) -> AskResponse:
    question = body.question.strip()
    if len(question) < 3:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "question is too short")
    if not ask_limiter.allow(user.id):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Bir saatte en fazla 30 soru sorulabilir. Biraz sonra tekrar deneyin.",
        )
    token = await session.scalar(select(Token).where(Token.symbol == symbol.upper()).limit(1))
    if token is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "token not found")
    try:
        result = await answer_question(
            session, get_embedder(), get_answerer(), question, token.id
        )
    except EmbeddingError as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            {"code": "ask_search_failed", "message": "embedding service failed"},
        ) from exc
    except AnswererUnavailable as exc:
        logger.warning("answerer unavailable for %s: %s", token.symbol, exc)
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            {"code": "ask_answer_failed", "message": "answer service failed"},
        ) from exc
    answer = result.answer
    if result.documents_searched == 0 and await session.scalar(
        select(func.count()).select_from(DocumentChunk).where(DocumentChunk.token_id == token.id)
    ):
        answer = STALE_DOCUMENTS_MESSAGE
    return AskResponse(
        answer=answer,
        answerable=result.answerable,
        grounded=result.grounded,
        model=result.model,
        citations=[
            Citation(
                id=chunk.id,
                title=chunk.title,
                source_uri=chunk.source_uri,
                snippet=_snippet(chunk.content),
                score=chunk.score,
            )
            for chunk in result.citations
        ],
        documents_searched=result.documents_searched,
    )
