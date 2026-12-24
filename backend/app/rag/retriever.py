from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Sequence

from app.rag.chunker import extract_policy_metadata
from app.rag.embeddings import (
    BaseEmbeddingProvider,
    EmbeddingConfigurationError,
    EmbeddingError,
)
from app.rag.vector_store import FaissVectorStore, SearchResult

RetrievalStatus = Literal[
    "ok",
    "empty_index",
    "no_results",
    "below_threshold",
    "conflicting_versions",
]

DEFAULT_ALLOWED_CATEGORIES: tuple[str, ...] = ("business_policy",)
_RESTRICTED_AUDIENCES = frozenset({"internal", "employee", "employees", "staff", "admin"})
_POLICY_DOC_PREFIX_RE = re.compile(r"^([A-Za-z]+-[A-Za-z]+)-\d+$")
_WHITESPACE_RE = re.compile(r"\s+")


class RetrievalError(RuntimeError):
    """Raised when retrieval fails due to invalid inputs or embedding/store errors."""


@dataclass(frozen=True)
class RetrievedChunk:
    """Structured retrieved policy chunk returned by PolicyRetrievalService."""

    document_id: str
    document_title: str
    version: str | None
    section_id: str
    section_title: str
    language: str
    category: str
    chunk_id: str
    score: float
    text: str
    source_filename: str
    source_path: str


@dataclass(frozen=True)
class RetrievalOutcome:
    """Result of policy retrieval including security and conflict diagnostics."""

    status: RetrievalStatus
    chunks: tuple[RetrievedChunk, ...]
    conflict_detected: bool = False
    conflict_details: tuple[str, ...] = ()
    filtered_out_security: int = 0
    filtered_out_low_score: int = 0
    filtered_out_duplicates: int = 0


def _derive_document_and_section_ids(
    metadata: dict[str, Any],
) -> tuple[str, str, str | None]:
    policy_id = metadata.get("policy_id")
    policy_version = metadata.get("policy_version")
    section_title = str(metadata.get("section_title") or "")
    heading_path = metadata.get("heading_path") or ()

    if policy_id is None and policy_version is None:
        extracted_id, extracted_ver = extract_policy_metadata(section_title, heading_path)
        policy_id = extracted_id
        policy_version = extracted_ver

    source_filename = str(metadata.get("source_filename") or "").strip()
    source_stem = Path(source_filename).stem if source_filename else "unknown_document"
    section_number = str(metadata.get("section_number") or "0").strip() or "0"

    if policy_id:
        pol_id_str = str(policy_id).strip()
        match = _POLICY_DOC_PREFIX_RE.match(pol_id_str)
        document_id = match.group(1) if match else pol_id_str
        section_id = pol_id_str
    else:
        document_id = source_stem
        section_id = section_number

    version_str = str(policy_version).strip() if policy_version else None
    return document_id, section_id, version_str


def _is_chunk_allowed(
    metadata: dict[str, Any] | None,
    allowed_categories: frozenset[str],
    allowed_source_filenames: frozenset[str] | None = None,
) -> bool:
    """Fail closed: allow only explicitly authorized category, optional source allowlist, and no internal markers."""
    if not isinstance(metadata, dict):
        return False

    raw_category = metadata.get("knowledge_category")
    if not isinstance(raw_category, str):
        return False

    category = raw_category.strip()
    if not category or category not in allowed_categories:
        return False

    if allowed_source_filenames is not None:
        raw_source = metadata.get("source_filename")
        if not isinstance(raw_source, str) or raw_source.strip() not in allowed_source_filenames:
            return False

    if category == "business_policy":
        if metadata.get("internal_only") is True:
            return False

        audience = metadata.get("audience")
        if isinstance(audience, str) and audience.strip().lower() in _RESTRICTED_AUDIENCES:
            return False

        visibility = metadata.get("visibility")
        if isinstance(visibility, str) and visibility.strip().lower() in _RESTRICTED_AUDIENCES:
            return False

    return True


def _normalize_text_fingerprint(text: str) -> str:
    return _WHITESPACE_RE.sub(" ", text.strip().lower())


def _detect_version_conflicts(chunks: Sequence[RetrievedChunk]) -> list[str]:
    """Detect conflicting versions of the same logical policy section within the same language."""
    versions_by_key: dict[tuple[str, str, str], set[str]] = {}
    chunks_by_key: dict[tuple[str, str, str], list[RetrievedChunk]] = {}

    for chunk in chunks:
        lang_key = chunk.language if chunk.language in ("ar", "en", "mixed") else "unknown"
        key = (chunk.document_id, chunk.section_id, lang_key)
        chunks_by_key.setdefault(key, []).append(chunk)
        if chunk.version:
            versions_by_key.setdefault(key, set()).add(chunk.version)

    conflicts: list[str] = []
    for key, versions in versions_by_key.items():
        if len(versions) > 1:
            doc_id, sec_id, lang_key = key
            sorted_vers = ", ".join(sorted(versions))
            conflicts.append(
                f"Conflicting versions ({sorted_vers}) for {doc_id}/{sec_id} [{lang_key}]."
            )

    return conflicts


class PolicyRetrievalService:
    """Secure bilingual policy retrieval over the existing FaissVectorStore."""

    def __init__(
        self,
        vector_store: FaissVectorStore,
        embedding_provider: BaseEmbeddingProvider,
        *,
        default_top_k: int = 5,
        min_similarity_score: float = 0.35,
        allowed_categories: Sequence[str] = DEFAULT_ALLOWED_CATEGORIES,
        allowed_source_filenames: Sequence[str] | None = None,
        allow_internal: bool = False,
    ) -> None:
        if default_top_k <= 0:
            raise ValueError("default_top_k must be positive.")
        if not -1.0 <= min_similarity_score <= 1.0:
            raise ValueError("min_similarity_score must be in [-1.0, 1.0] for IndexFlatIP.")
        if not allowed_categories:
            raise ValueError("allowed_categories must not be empty.")

        cleaned_categories = frozenset(c.strip() for c in allowed_categories if c.strip())
        if not cleaned_categories:
            raise ValueError("allowed_categories must contain at least one non-empty category.")
        non_customer = cleaned_categories - frozenset(DEFAULT_ALLOWED_CATEGORIES)
        if non_customer and not allow_internal:
            raise PermissionError(
                f"Categories {sorted(non_customer)} require explicit allow_internal=True authorization."
            )

        self.vector_store = vector_store
        self.embedding_provider = embedding_provider
        self.default_top_k = default_top_k
        self.min_similarity_score = float(min_similarity_score)
        self.allowed_categories = cleaned_categories
        self.allow_internal = allow_internal
        self.allowed_source_filenames: frozenset[str] | None = (
            frozenset(name.strip() for name in allowed_source_filenames if name.strip())
            if allowed_source_filenames is not None
            else None
        )
        if allowed_source_filenames is not None and not self.allowed_source_filenames:
            raise ValueError("allowed_source_filenames must contain at least one filename.")

    def _to_retrieved_chunk(self, result: SearchResult) -> RetrievedChunk:
        metadata = result.metadata if isinstance(result.metadata, dict) else {}
        document_id, section_id, version = _derive_document_and_section_ids(metadata)

        document_title = str(
            metadata.get("doc_title")
            or metadata.get("source_filename")
            or document_id
        ).strip()
        section_title = str(metadata.get("section_title") or section_id).strip()
        language = str(metadata.get("language") or "unknown").strip() or "unknown"
        category = str(metadata.get("knowledge_category") or "").strip()
        source_filename = str(metadata.get("source_filename") or "").strip()
        source_path = str(metadata.get("source_path") or source_filename).strip()
        text = str(result.text or result.raw_text or "").strip()

        return RetrievedChunk(
            document_id=document_id,
            document_title=document_title,
            version=version,
            section_id=section_id,
            section_title=section_title,
            language=language,
            category=category,
            chunk_id=result.chunk_id,
            score=float(result.score),
            text=text,
            source_filename=source_filename,
            source_path=source_path,
        )

    def retrieve(
        self,
        query: str,
        *,
        top_k: int | None = None,
        min_similarity_score: float | None = None,
    ) -> RetrievalOutcome:
        """Embed query, search FAISS, apply fail-closed security filters, deduplicate, and check conflicts."""
        if not isinstance(query, str) or not query.strip():
            raise ValueError("Query must be a non-empty string.")

        effective_top_k = self.default_top_k if top_k is None else top_k
        if effective_top_k <= 0:
            raise ValueError("top_k must be positive.")

        effective_threshold = (
            self.min_similarity_score
            if min_similarity_score is None
            else float(min_similarity_score)
        )
        if not -1.0 <= effective_threshold <= 1.0:
            raise ValueError("min_similarity_score must be in [-1.0, 1.0].")

        # Handle missing/uninitialized index safely without raising opaque errors
        if self.vector_store.index is None:
            if not self.vector_store.exists():
                return RetrievalOutcome(status="empty_index", chunks=())
            self.vector_store.load()

        assert self.vector_store.index is not None
        ntotal = int(self.vector_store.index.ntotal)
        if ntotal == 0:
            return RetrievalOutcome(status="empty_index", chunks=())

        # Search all indexed candidates up to a bounded cap so internal chunks
        # never crowd out valid business_policy chunks during fail-closed filtering.
        candidate_k = min(ntotal, max(effective_top_k * 10, 50))
        try:
            raw_results = self.vector_store.search(
                query=query.strip(),
                embedding_provider=self.embedding_provider,
                top_k=candidate_k,
                knowledge_category=None,
            )
        except EmbeddingConfigurationError:
            raise
        except EmbeddingError as exc:
            raise RetrievalError(
                f"Failed to embed retrieval query: {type(exc).__name__}"
            ) from exc

        if not raw_results:
            return RetrievalOutcome(status="no_results", chunks=())

        # Sort deterministically by descending cosine similarity, then chunk_id
        ordered_results = sorted(
            raw_results,
            key=lambda r: (-float(r.score), str(r.chunk_id)),
        )

        filtered_security = 0
        filtered_low_score = 0
        filtered_duplicates = 0
        seen_chunk_ids: set[str] = set()
        seen_fingerprints: set[tuple[str, str]] = set()
        accepted: list[RetrievedChunk] = []

        for result in ordered_results:
            # 1. Fail-closed security check BEFORE threshold/dedup/return
            if not _is_chunk_allowed(
                result.metadata,
                self.allowed_categories,
                allowed_source_filenames=self.allowed_source_filenames,
            ):
                filtered_security += 1
                continue

            # 2. Validate non-empty text
            chunk_text = str(result.text or result.raw_text or "").strip()
            if not chunk_text:
                filtered_duplicates += 1
                continue

            # 3. Threshold filtering on cosine similarity (IndexFlatIP with L2-normalized vectors)
            if float(result.score) < effective_threshold:
                filtered_low_score += 1
                continue

            # 4. Deduplicate by chunk_id and normalized content within same language
            if result.chunk_id in seen_chunk_ids:
                filtered_duplicates += 1
                continue
            chunk = self._to_retrieved_chunk(result)
            fingerprint = (chunk.language, _normalize_text_fingerprint(chunk.text))
            if fingerprint in seen_fingerprints:
                filtered_duplicates += 1
                continue

            seen_chunk_ids.add(chunk.chunk_id)
            seen_fingerprints.add(fingerprint)
            accepted.append(chunk)
            if len(accepted) >= effective_top_k:
                break

        if not accepted:
            status: RetrievalStatus = (
                "below_threshold" if filtered_low_score > 0 else "no_results"
            )
            return RetrievalOutcome(
                status=status,
                chunks=(),
                filtered_out_security=filtered_security,
                filtered_out_low_score=filtered_low_score,
                filtered_out_duplicates=filtered_duplicates,
            )

        conflicts = _detect_version_conflicts(accepted)
        if conflicts:
            return RetrievalOutcome(
                status="conflicting_versions",
                chunks=tuple(accepted),
                conflict_detected=True,
                conflict_details=tuple(conflicts),
                filtered_out_security=filtered_security,
                filtered_out_low_score=filtered_low_score,
                filtered_out_duplicates=filtered_duplicates,
            )

        return RetrievalOutcome(
            status="ok",
            chunks=tuple(accepted),
            filtered_out_security=filtered_security,
            filtered_out_low_score=filtered_low_score,
            filtered_out_duplicates=filtered_duplicates,
        )
