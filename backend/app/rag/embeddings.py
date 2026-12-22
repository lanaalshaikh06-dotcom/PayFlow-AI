from __future__ import annotations

import hashlib
import re
import time
from abc import ABC, abstractmethod
from typing import Iterable, Sequence

import numpy as np

from app.config import RagSettings, get_rag_settings


class EmbeddingError(RuntimeError):
    """Base error for embedding generation and validation."""


class EmbeddingConfigurationError(EmbeddingError):
    """Raised when embedding provider configuration or API key is missing/invalid."""


class EmbeddingAPIError(EmbeddingError):
    """Raised when the remote embedding API fails after retries."""


class EmbeddingValidationError(EmbeddingError):
    """Raised when returned vectors have invalid dimensions, NaNs, or zero norms."""


def l2_normalize_vectors(
    vectors: np.ndarray,
    expected_dimension: int | None = None,
) -> np.ndarray:
    """Validate shape, finiteness, and dimension, then L2-normalize to float32."""
    arr = np.asarray(vectors, dtype=np.float32)
    if arr.ndim != 2 or arr.shape[0] == 0 or arr.shape[1] == 0:
        raise EmbeddingValidationError(
            f"Expected non-empty 2D embedding matrix, got shape {arr.shape}."
        )

    if not np.all(np.isfinite(arr)):
        raise EmbeddingValidationError(
            "Embedding matrix contains NaN or infinite values."
        )

    if expected_dimension is not None and arr.shape[1] != expected_dimension:
        raise EmbeddingValidationError(
            f"Inconsistent embedding dimension: expected {expected_dimension}, got {arr.shape[1]}."
        )

    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    if np.any(norms <= 0.0):
        raise EmbeddingValidationError(
            "Cannot L2-normalize zero-norm embedding vector."
        )

    return (arr / norms).astype(np.float32)


def _batched(items: Sequence[str], batch_size: int) -> Iterable[Sequence[str]]:
    for start in range(0, len(items), batch_size):
        yield items[start : start + batch_size]


class BaseEmbeddingProvider(ABC):
    """Abstract interface for multilingual text embedding providers."""

    provider_name: str
    model_id: str

    @abstractmethod
    def embed_documents(self, texts: Sequence[str]) -> np.ndarray:
        """Embed a sequence of document texts into an L2-normalized float32 matrix."""

    @abstractmethod
    def embed_query(self, query: str) -> np.ndarray:
        """Embed a single query string into an L2-normalized 1D float32 vector."""


class GeminiEmbeddingProvider(BaseEmbeddingProvider):
    """Configurable Google Gen AI embedding provider with batching, timeouts, and retries."""

    provider_name = "gemini"

    def __init__(
        self,
        settings: RagSettings | None = None,
        client: object | None = None,
    ) -> None:
        self.settings = settings or get_rag_settings()
        self.model_id = self.settings.gemini_embedding_model
        self._client = client
        self._detected_dimension: int | None = self.settings.embedding_dimension

    def _get_client(self) -> object:
        if self._client is not None:
            return self._client

        api_key = (self.settings.gemini_api_key or "").strip()
        if not api_key:
            raise EmbeddingConfigurationError(
                "GEMINI_API_KEY is not set. Configure it in backend/.env or environment variables."
            )

        from google import genai
        from google.genai import types

        timeout_ms = int(self.settings.embedding_timeout_seconds * 1000)
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=timeout_ms),
        )
        return self._client

    def _call_embed_api(self, texts: Sequence[str], task_type: str) -> np.ndarray:
        from google.genai import types

        client = self._get_client()
        config_kwargs: dict[str, object] = {"task_type": task_type}
        if self.settings.embedding_dimension is not None:
            config_kwargs["output_dimensionality"] = self.settings.embedding_dimension

        config = types.EmbedContentConfig(**config_kwargs)

        last_exc: Exception | None = None
        max_attempts = self.settings.embedding_max_retries + 1

        for attempt in range(max_attempts):
            try:
                response = client.models.embed_content(  # type: ignore[attr-defined]
                    model=self.model_id,
                    contents=list(texts),
                    config=config,
                )
                embeddings = getattr(response, "embeddings", None)
                if not embeddings or len(embeddings) != len(texts):
                    got = len(embeddings) if embeddings else 0
                    raise EmbeddingAPIError(
                        f"Expected {len(texts)} embeddings from Gemini API, got {got}."
                    )

                raw_matrix = [list(item.values) for item in embeddings]
                arr = np.asarray(raw_matrix, dtype=np.float32)
                normalized = l2_normalize_vectors(
                    arr, expected_dimension=self._detected_dimension
                )
                if self._detected_dimension is None:
                    self._detected_dimension = int(normalized.shape[1])
                return normalized
            except EmbeddingValidationError:
                raise
            except Exception as exc:
                last_exc = exc
                status_code = getattr(exc, "status_code", None) or getattr(
                    exc, "code", None
                )
                # Do not retry authentication or bad-request errors
                if status_code in (400, 401, 403, 404):
                    raise EmbeddingAPIError(
                        f"Gemini embedding request failed ({status_code}): {type(exc).__name__}"
                    ) from exc

                if attempt < max_attempts - 1:
                    delay = self.settings.embedding_retry_base_delay * (2**attempt)
                    if delay > 0:
                        time.sleep(delay)

        raise EmbeddingAPIError(
            f"Gemini embedding request failed after {max_attempts} attempt(s): {type(last_exc).__name__}"
        ) from last_exc

    def embed_documents(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            raise EmbeddingValidationError("Cannot embed an empty list of documents.")

        batches: list[np.ndarray] = []
        for batch in _batched(texts, self.settings.embedding_batch_size):
            batches.append(self._call_embed_api(batch, task_type="RETRIEVAL_DOCUMENT"))

        return np.vstack(batches).astype(np.float32)

    def embed_query(self, query: str) -> np.ndarray:
        if not query or not query.strip():
            raise EmbeddingValidationError("Query text must not be empty.")
        matrix = self._call_embed_api([query], task_type="RETRIEVAL_QUERY")
        return matrix[0]


_TOKEN_RE = re.compile(r"[\w\u0600-\u06FF]+", re.UNICODE)


class MockEmbeddingProvider(BaseEmbeddingProvider):
    """Deterministic multilingual (Arabic + English) hash-based embedding provider for tests."""

    provider_name = "mock"

    def __init__(
        self,
        dimension: int = 64,
        model_id: str = "mock-multilingual-v1",
    ) -> None:
        if dimension <= 0:
            raise ValueError("dimension must be positive")
        self.dimension = dimension
        self.model_id = model_id

    def _encode_single(self, text: str) -> np.ndarray:
        vec = np.zeros(self.dimension, dtype=np.float32)
        tokens = _TOKEN_RE.findall(text.lower())
        if not tokens:
            tokens = [text.strip() or "<empty>"]

        # Word tokens + character 3-grams for Arabic/English morphological matching
        features: list[str] = list(tokens)
        for tok in tokens:
            if len(tok) >= 3:
                for i in range(len(tok) - 2):
                    features.append(tok[i : i + 3])

        for feat in features:
            digest = hashlib.sha256(feat.encode("utf-8")).digest()
            bucket = int.from_bytes(digest[:4], "big") % self.dimension
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[bucket] += sign

        if np.linalg.norm(vec) == 0.0:
            vec[0] = 1.0
        return vec

    def embed_documents(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            raise EmbeddingValidationError("Cannot embed an empty list of documents.")
        matrix = np.vstack([self._encode_single(t) for t in texts])
        return l2_normalize_vectors(matrix, expected_dimension=self.dimension)

    def embed_query(self, query: str) -> np.ndarray:
        if not query or not query.strip():
            raise EmbeddingValidationError("Query text must not be empty.")
        matrix = l2_normalize_vectors(
            self._encode_single(query).reshape(1, -1),
            expected_dimension=self.dimension,
        )
        return matrix[0]
