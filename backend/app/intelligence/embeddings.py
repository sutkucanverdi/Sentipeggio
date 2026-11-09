"""Embedding providers: Gemini for real use, a deterministic hasher for offline use."""

import hashlib
import math
import re
from typing import Protocol

import httpx

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"


class EmbeddingError(RuntimeError):
    pass


class EmbeddingProvider(Protocol):
    model_id: str

    async def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    async def embed_query(self, text: str) -> list[float]: ...


def _normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vector))
    return [x / norm for x in vector] if norm else vector


class HashingEmbedder:
    """Bag-of-words feature hashing: no network, stable output, usable retrieval quality."""

    model_id = "offline-hashing-v1"

    def __init__(self, dimensions: int) -> None:
        self.dimensions = dimensions

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            digest = hashlib.sha256(word.encode()).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimensions
            vector[index] += 1.0 if digest[4] % 2 else -1.0
        return _normalize(vector)

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    async def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


class GeminiEmbedder:
    def __init__(
        self,
        api_key: str,
        model: str,
        dimensions: int,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.model = model
        self.model_id = model
        self.dimensions = dimensions
        self._client = httpx.AsyncClient(
            base_url=GEMINI_BASE_URL,
            headers={"x-goog-api-key": api_key},
            timeout=30,
            transport=transport,
        )

    async def _batch(self, texts: list[str], task_type: str) -> list[list[float]]:
        body = {
            "requests": [
                {
                    "model": f"models/{self.model}",
                    "content": {"parts": [{"text": text}]},
                    "taskType": task_type,
                    "outputDimensionality": self.dimensions,
                }
                for text in texts
            ]
        }
        try:
            response = await self._client.post(
                f"/models/{self.model}:batchEmbedContents", json=body
            )
            response.raise_for_status()
            embeddings = response.json()["embeddings"]
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise EmbeddingError(f"embedding request failed: {type(exc).__name__}") from exc
        if len(embeddings) != len(texts):
            raise EmbeddingError("embedding response length mismatch")
        # Reduced-dimension Gemini vectors are not unit length.
        return [_normalize(item["values"]) for item in embeddings]

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return await self._batch(texts, "RETRIEVAL_DOCUMENT")

    async def embed_query(self, text: str) -> list[float]:
        return (await self._batch([text], "RETRIEVAL_QUERY"))[0]
