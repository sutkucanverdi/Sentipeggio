"""Document ingestion: extract text, split into chunks, embed, and search."""

import hashlib
import io
import math
import re
from dataclasses import dataclass
from html.parser import HTMLParser

from pgvector.sqlalchemy import Vector
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from sqlalchemy import Float, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.intelligence.embeddings import EmbeddingProvider
from app.models import DocumentChunk
from app.models.enums import DocumentSourceType

CHUNK_SIZE = 1200
CHUNK_OVERLAP = 150
EMBED_BATCH_SIZE = 32


class DocumentError(ValueError):
    """The document could not be read or contains no usable text."""


def extract_pdf_text(data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data))
        text = "\n\n".join(page.extract_text() or "" for page in reader.pages)
    except (PdfReadError, ValueError, KeyError, OSError) as exc:
        raise DocumentError("unreadable PDF") from exc
    if not text.strip():
        raise DocumentError("PDF has no extractable text (scanned images need OCR first)")
    return text


class _TextExtractor(HTMLParser):
    _SKIP = {"script", "style", "nav", "footer", "header", "noscript", "svg"}
    _BLOCK = {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "br", "section"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in self._SKIP:
            self._skip_depth += 1
        elif tag in self._BLOCK:
            self.parts.append("\n\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIP and self._skip_depth:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip_depth:
            self.parts.append(data)


def extract_html_text(html: str) -> str:
    """Used for GitBook pages and other HTML documentation."""
    parser = _TextExtractor()
    parser.feed(html)
    return "".join(parser.parts)


def normalize_text(text: str) -> str:
    text = re.sub(r"[ \t]+", " ", text.replace("\r\n", "\n"))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Window over paragraphs; a paragraph longer than the window is split on sentences."""
    if overlap >= size:
        raise ValueError("overlap must be smaller than chunk size")
    pieces: list[str] = []
    for paragraph in re.split(r"\n\s*\n", normalize_text(text)):
        if len(paragraph) <= size:
            pieces.append(paragraph)
            continue
        pieces.extend(_split_long(paragraph, size))

    chunks: list[str] = []
    current = ""
    for piece in filter(None, (p.strip() for p in pieces)):
        if current and len(current) + len(piece) + 2 > size:
            chunks.append(current)
            tail = current[-overlap:] if overlap else ""
            current = f"{tail}\n\n{piece}" if len(tail) + len(piece) + 2 <= size else piece
        else:
            current = f"{current}\n\n{piece}" if current else piece
    if current:
        chunks.append(current)
    return chunks


def _split_long(paragraph: str, size: int) -> list[str]:
    out: list[str] = []
    current = ""
    for sentence in re.split(r"(?<=[.!?])\s+", paragraph):
        while len(sentence) > size:
            out.append(sentence[:size])
            sentence = sentence[size:]
        if current and len(current) + len(sentence) + 1 > size:
            out.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        out.append(current)
    return out


def document_hash(text: str) -> str:
    return hashlib.sha256(normalize_text(text).encode()).hexdigest()


async def ingest_document(
    session: AsyncSession,
    embedder: EmbeddingProvider,
    text: str,
    source_type: DocumentSourceType,
    source_uri: str,
    title: str = "",
    token_id: str | None = None,
) -> int:
    """Store a document's chunks and return how many were added (0 if already known)."""
    digest = document_hash(text)
    known = await session.execute(
        select(DocumentChunk.id)
        .where(
            DocumentChunk.document_hash == digest,
            DocumentChunk.embedding_model == embedder.model_id,
        )
        .limit(1)
    )
    if known.first() is not None:
        return 0

    chunks = chunk_text(text)
    if not chunks:
        raise DocumentError("document has no text")

    vectors: list[list[float]] = []
    for start in range(0, len(chunks), EMBED_BATCH_SIZE):
        vectors.extend(await embedder.embed_documents(chunks[start : start + EMBED_BATCH_SIZE]))

    session.add_all(
        DocumentChunk(
            token_id=token_id,
            source_type=source_type,
            source_uri=source_uri[:1000],
            title=title[:300],
            document_hash=digest,
            chunk_index=index,
            embedding_model=embedder.model_id,
            content=chunk,
            embedding=vector,
        )
        for index, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
    )
    await session.commit()
    return len(chunks)


@dataclass(frozen=True, slots=True)
class RetrievedChunk:
    id: str
    content: str
    title: str
    source_uri: str
    score: float


def _cosine(a: list[float], b: list[float]) -> float:
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return sum(x * y for x, y in zip(a, b, strict=True)) / norm if norm else 0.0


def build_vector_search(
    query_vector: list[float], model_id: str, token_id: str | None, limit: int
):
    """pgvector query. ``<=>`` is cosine distance and is served by the HNSW index."""
    vector_type = Vector(get_settings().embedding_dim)
    distance = DocumentChunk.embedding.op("<=>", return_type=Float())(
        literal(query_vector, vector_type)
    )
    statement = (
        select(DocumentChunk, distance.label("distance"))
        .where(DocumentChunk.embedding_model == model_id)
        .order_by(distance)
        .limit(limit)
    )
    if token_id is not None:
        statement = statement.where(DocumentChunk.token_id == token_id)
    return statement


async def search_chunks(
    session: AsyncSession,
    embedder: EmbeddingProvider,
    query: str,
    token_id: str | None = None,
    limit: int = 5,
) -> list[RetrievedChunk]:
    query_vector = await embedder.embed_query(query)

    if session.get_bind().dialect.name == "postgresql":
        rows = await session.execute(
            build_vector_search(query_vector, embedder.model_id, token_id, limit)
        )
        scored = [(chunk, 1 - float(distance)) for chunk, distance in rows.all()]
    else:
        statement = select(DocumentChunk).where(DocumentChunk.embedding_model == embedder.model_id)
        if token_id is not None:
            statement = statement.where(DocumentChunk.token_id == token_id)
        chunks = (await session.execute(statement)).scalars().all()
        scored = sorted(
            ((chunk, _cosine(query_vector, chunk.embedding)) for chunk in chunks),
            key=lambda pair: pair[1],
            reverse=True,
        )[:limit]

    return [
        RetrievedChunk(chunk.id, chunk.content, chunk.title, chunk.source_uri, score)
        for chunk, score in scored
    ]
