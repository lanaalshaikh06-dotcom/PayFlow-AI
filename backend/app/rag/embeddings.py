from __future__ import annotations

import hashlib
import math
import re
import time
from abc import ABC, abstractmethod
from typing import Any, Iterable, Sequence

import numpy as np

from app.config import RagSettings, get_rag_settings

GEMINI_FORMAT_MODE = "gemini_embedding_2_prompt_v1"
DEFAULT_GEMINI_QUERY_TASK = "search result"

_DOC_PREFIX_RE = re.compile(r"^\s*title\s*:.*?\|\s*text\s*:", re.IGNORECASE | re.DOTALL)
_QUERY_PREFIX_RE = re.compile(r"^\s*task\s*:.*?\|\s*query\s*:", re.IGNORECASE | re.DOTALL)


class EmbeddingError(RuntimeError):
    """Base error for embedding generation and validation."""


class EmbeddingConfigurationError(EmbeddingError):
    """Raised when embedding provider configuration or API key is missing/invalid."""


class EmbeddingAPIError(EmbeddingError):
    """Raised when the remote embedding API fails after retries."""


class EmbeddingValidationError(EmbeddingError):
    """Raised when returned vectors have invalid dimensions, NaNs, or zero norms."""


def format_document_for_gemini(text: str, title: str | None = None) -> str:
    """Apply Gemini Embedding 2 documented document formatting without duplicating prefixes."""
    cleaned = text.strip()
    if not cleaned:
        raise EmbeddingValidationError("Document text must not be empty.")

    if _DOC_PREFIX_RE.match(cleaned):
        return cleaned

    clean_title = " ".join((title or "").split()) or "none"
    return f"title: {clean_title} | text: {cleaned}"


def format_query_for_gemini(
    query: str,
    task: str = DEFAULT_GEMINI_QUERY_TASK,
) -> str:
    """Apply Gemini Embedding 2 documented query formatting without duplicating prefixes."""
    cleaned = query.strip()
    if not cleaned:
        raise EmbeddingValidationError("Query text must not be empty.")

    if _QUERY_PREFIX_RE.match(cleaned):
        return cleaned

    clean_task = " ".join((task or "").split()) or DEFAULT_GEMINI_QUERY_TASK
    return f"task: {clean_task} | query: {cleaned}"


def l2_normalize_vectors(
    vectors: np.ndarray,
    expected_dimension: int | None = None,
) -> np.ndarray:
    """Validate shape, numeric dtype, finiteness, and dimension, then L2-normalize to float32."""
    raw = np.asarray(vectors)
    if raw.dtype == np.bool_ or raw.dtype.kind not in ("i", "u", "f"):
        raise EmbeddingValidationError(
            f"Expected numeric embedding matrix, got dtype {raw.dtype}."
        )

    arr = raw.astype(np.float32, copy=False)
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


def _validate_and_extract_embeddings(
    embeddings: object,
    expected_count: int,
    expected_dimension: int | None = None,
) -> np.ndarray:
    """Validate API embedding response count, structure, numeric finiteness, and dimensions."""
    if not isinstance(embeddings, Sequence) or isinstance(embeddings, (str, bytes)):
        raise EmbeddingValidationError(
            f"Expected sequence of embeddings from Gemini API, got {type(embeddings).__name__}."
        )

    if len(embeddings) != expected_count:
        raise EmbeddingValidationError(
            f"Expected {expected_count} embedding(s) from Gemini API, got {len(embeddings)}."
        )

    rows: list[list[float]] = []
    row_dim: int | None = expected_dimension

    for idx, item in enumerate(embeddings):
        values = getattr(item, "values", None)
        if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
            raise EmbeddingValidationError(
                f"Embedding at index {idx} is missing a numeric 'values' sequence."
            )
        if len(values) == 0:
            raise EmbeddingValidationError(
                f"Embedding at index {idx} has empty values."
            )

        parsed_row: list[float] = []
        for elem_idx, elem in enumerate(values):
            if isinstance(elem, bool) or not isinstance(elem, (int, float, np.number)):
                raise EmbeddingValidationError(
                    f"Embedding at index {idx}, position {elem_idx} contains non-numeric value."
                )
            val = float(elem)
            if not math.isfinite(val):
                raise EmbeddingValidationError(
                    f"Embedding at index {idx}, position {elem_idx} contains non-finite value."
                )
            parsed_row.append(val)

        if row_dim is None:
            row_dim = len(parsed_row)
        elif len(parsed_row) != row_dim:
            raise EmbeddingValidationError(
                f"Inconsistent embedding dimension at index {idx}: expected {row_dim}, got {len(parsed_row)}."
            )

        rows.append(parsed_row)

    return l2_normalize_vectors(
        np.asarray(rows, dtype=np.float32),
        expected_dimension=expected_dimension,
    )


def _batched_pairs(
    items: Sequence[tuple[str, str | None]],
    batch_size: int,
) -> Iterable[Sequence[tuple[str, str | None]]]:
    for start in range(0, len(items), batch_size):
        yield items[start : start + batch_size]


class BaseEmbeddingProvider(ABC):
    """Abstract interface for multilingual text embedding providers."""

    provider_name: str
    model_id: str

    def get_configured_dimension(self) -> int | None:
        """Return fixed configured output dimension if known before calling the API."""
        return None

    def get_formatting_config(self) -> dict[str, Any]:
        """Return serializable prompt/formatting configuration for index compatibility checks."""
        return {
            "format_mode": "none",
            "document_prefix_template": None,
            "query_prefix_template": None,
            "query_task": None,
            "uses_chunk_title": False,
        }

    @abstractmethod
    def embed_documents(
        self,
        texts: Sequence[str],
        titles: Sequence[str | None] | None = None,
    ) -> np.ndarray:
        """Embed a sequence of document texts into an L2-normalized float32 matrix."""

    @abstractmethod
    def embed_query(self, query: str) -> np.ndarray:
        """Embed a single query string into an L2-normalized 1D float32 vector."""


class GeminiEmbeddingProvider(BaseEmbeddingProvider):
    """Configurable Google Gen AI Gemini Embedding 2 provider with independent Content inputs."""

    provider_name = "gemini"

    def __init__(
        self,
        settings: RagSettings | None = None,
        client: object | None = None,
    ) -> None:
        self.settings = settings or get_rag_settings()
        self.model_id = self.settings.gemini_embedding_model
        self.query_task = (
            " ".join((self.settings.embedding_query_task or "").split())
            or DEFAULT_GEMINI_QUERY_TASK
        )
        self._client = client
        self._detected_dimension: int | None = self.settings.embedding_dimension

    def get_configured_dimension(self) -> int | None:
        return self.settings.embedding_dimension

    def get_formatting_config(self) -> dict[str, Any]:
        return {
            "format_mode": GEMINI_FORMAT_MODE,
            "document_prefix_template": "title: {title} | text: {content}",
            "query_prefix_template": f"task: {self.query_task} | query: {{content}}",
            "query_task": self.query_task,
            "uses_chunk_title": True,
        }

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

    def _build_content_items(self, formatted_texts: Sequence[str]) -> list[object]:
        """Wrap every input text in its own Content object so outputs remain independent."""
        from google.genai import types

        return [
            types.Content(parts=[types.Part.from_text(text=item)])
            for item in formatted_texts
        ]

    def _build_embed_config(self) -> object | None:
        """Build EmbedContentConfig without unsupported task_type for Gemini Embedding 2."""
        from google.genai import types

        if self.settings.embedding_dimension is not None:
            return types.EmbedContentConfig(
                output_dimensionality=self.settings.embedding_dimension
            )
        return None

    def _call_embed_api(self, formatted_texts: Sequence[str]) -> np.ndarray:
        client = self._get_client()
        contents = self._build_content_items(formatted_texts)
        config = self._build_embed_config()

        last_exc: Exception | None = None
        max_attempts = self.settings.embedding_max_retries + 1

        for attempt in range(max_attempts):
            try:
                response = client.models.embed_content(  # type: ignore[attr-defined]
                    model=self.model_id,
                    contents=contents,
                    config=config,
                )
                embeddings = getattr(response, "embeddings", None)
                normalized = _validate_and_extract_embeddings(
                    embeddings=embeddings,
                    expected_count=len(formatted_texts),
                    expected_dimension=self._detected_dimension,
                )
                if self._detected_dimension is None:
                    self._detected_dimension = int(normalized.shape[1])
                return normalized
            except (EmbeddingValidationError, EmbeddingAPIError):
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

    def embed_documents(
        self,
        texts: Sequence[str],
        titles: Sequence[str | None] | None = None,
    ) -> np.ndarray:
        if not texts:
            raise EmbeddingValidationError("Cannot embed an empty list of documents.")
        if titles is not None and len(titles) != len(texts):
            raise EmbeddingValidationError(
                f"Length mismatch: got {len(texts)} document(s) and {len(titles)} title(s)."
            )

        pairs: list[tuple[str, str | None]] = [
            (text, titles[idx] if titles is not None else None)
            for idx, text in enumerate(texts)
        ]

        batches: list[np.ndarray] = []
        for batch in _batched_pairs(pairs, self.settings.embedding_batch_size):
            formatted = [
                format_document_for_gemini(text=text, title=title)
                for text, title in batch
            ]
            batches.append(self._call_embed_api(formatted))

        return np.vstack(batches).astype(np.float32)

    def embed_query(self, query: str) -> np.ndarray:
        formatted = format_query_for_gemini(query=query, task=self.query_task)
        matrix = self._call_embed_api([formatted])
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

    def get_configured_dimension(self) -> int | None:
        return self.dimension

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

    def embed_documents(
        self,
        texts: Sequence[str],
        titles: Sequence[str | None] | None = None,
    ) -> np.ndarray:
        if not texts:
            raise EmbeddingValidationError("Cannot embed an empty list of documents.")
        if titles is not None and len(titles) != len(texts):
            raise EmbeddingValidationError(
                f"Length mismatch: got {len(texts)} document(s) and {len(titles)} title(s)."
            )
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
