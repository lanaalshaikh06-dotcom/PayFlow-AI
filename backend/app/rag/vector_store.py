from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import faiss
import numpy as np

from app.rag.embeddings import (
    BaseEmbeddingProvider,
    EmbeddingValidationError,
    l2_normalize_vectors,
)
from app.rag.models import DocumentChunk


class VectorStoreError(RuntimeError):
    """Base error for FAISS vector store operations."""


class VectorStoreCorruptionError(VectorStoreError):
    """Raised when persisted FAISS index, chunks, or ID mappings fail validation."""


class IncompatibleIndexError(VectorStoreError):
    """Raised when the embedding model or vector dimension mismatches the stored index."""


@dataclass(frozen=True)
class IndexUpsertSummary:
    """Summary returned after adding chunks to the FAISS store."""

    added: int
    skipped_duplicates: int
    total_indexed: int


@dataclass(frozen=True)
class SearchResult:
    """Single retrieved chunk with similarity score and FAISS/chunk IDs."""

    faiss_id: int
    chunk_id: str
    score: float
    text: str
    raw_text: str
    metadata: dict[str, Any]


class FaissVectorStore:
    """Persistent FAISS IndexFlatIP store with separate JSONL chunk & ID mapping storage."""

    INDEX_FILENAME = "index.faiss"
    CHUNKS_FILENAME = "chunks.jsonl"
    MAPPING_FILENAME = "id_mapping.json"
    META_FILENAME = "index_meta.json"

    def __init__(self, index_dir: Path | str) -> None:
        self.index_dir = Path(index_dir).resolve()
        self.index_path = self.index_dir / self.INDEX_FILENAME
        self.chunks_path = self.index_dir / self.CHUNKS_FILENAME
        self.mapping_path = self.index_dir / self.MAPPING_FILENAME
        self.meta_path = self.index_dir / self.META_FILENAME

        self.index: faiss.IndexFlatIP | None = None
        self.chunks_by_id: dict[str, dict[str, Any]] = {}
        self.faiss_to_chunk_id: dict[int, str] = {}
        self.meta: dict[str, Any] = {}

    def exists(self) -> bool:
        return (
            self.index_path.is_file()
            and self.chunks_path.is_file()
            and self.mapping_path.is_file()
            and self.meta_path.is_file()
        )

    def _validate_loaded_state(self) -> None:
        if self.index is None:
            raise VectorStoreCorruptionError("FAISS index is not loaded.")

        ntotal = int(self.index.ntotal)
        dim = int(self.index.d)
        expected_dim = self.meta.get("dimensions")
        expected_count = self.meta.get("indexed_chunk_count")

        if expected_dim != dim:
            raise VectorStoreCorruptionError(
                f"Index dimension mismatch: index.d={dim}, index_meta.dimensions={expected_dim}."
            )
        if expected_count != ntotal:
            raise VectorStoreCorruptionError(
                f"Index count mismatch: index.ntotal={ntotal}, index_meta.indexed_chunk_count={expected_count}."
            )
        if len(self.faiss_to_chunk_id) != ntotal:
            raise VectorStoreCorruptionError(
                f"ID mapping count ({len(self.faiss_to_chunk_id)}) does not match index.ntotal ({ntotal})."
            )
        if len(self.chunks_by_id) != ntotal:
            raise VectorStoreCorruptionError(
                f"Chunks count ({len(self.chunks_by_id)}) does not match index.ntotal ({ntotal})."
            )

        for fid in range(ntotal):
            if fid not in self.faiss_to_chunk_id:
                raise VectorStoreCorruptionError(
                    f"Missing FAISS ID {fid} in id_mapping.json."
                )
            cid = self.faiss_to_chunk_id[fid]
            if cid not in self.chunks_by_id:
                raise VectorStoreCorruptionError(
                    f"Mapped chunk_id '{cid}' for FAISS ID {fid} is missing from chunks.jsonl."
                )
            record = self.chunks_by_id[cid]
            if record.get("faiss_id") != fid:
                raise VectorStoreCorruptionError(
                    f"Inconsistent faiss_id in chunks.jsonl for chunk_id '{cid}': expected {fid}, got {record.get('faiss_id')}."
                )

    def load(self) -> None:
        """Load persisted FAISS index, chunks, mappings, and metadata, validating integrity."""
        missing = [
            p.name
            for p in (
                self.index_path,
                self.chunks_path,
                self.mapping_path,
                self.meta_path,
            )
            if not p.is_file()
        ]
        if missing:
            raise VectorStoreCorruptionError(
                f"Cannot load FAISS store from {self.index_dir}; missing file(s): {missing}."
            )

        try:
            self.index = faiss.read_index(str(self.index_path))
            self.meta = json.loads(self.meta_path.read_text(encoding="utf-8"))
            raw_mapping = json.loads(self.mapping_path.read_text(encoding="utf-8"))
            self.faiss_to_chunk_id = {int(k): str(v) for k, v in raw_mapping.items()}

            self.chunks_by_id = {}
            with self.chunks_path.open("r", encoding="utf-8") as fh:
                for line_no, line in enumerate(fh, start=1):
                    stripped = line.strip()
                    if not stripped:
                        continue
                    record = json.loads(stripped)
                    cid = record.get("chunk_id")
                    if not cid:
                        raise VectorStoreCorruptionError(
                            f"Missing chunk_id in chunks.jsonl at line {line_no}."
                        )
                    if cid in self.chunks_by_id:
                        raise VectorStoreCorruptionError(
                            f"Duplicate chunk_id '{cid}' in chunks.jsonl."
                        )
                    self.chunks_by_id[cid] = record
        except VectorStoreCorruptionError:
            raise
        except Exception as exc:
            raise VectorStoreCorruptionError(
                f"Failed to parse persisted FAISS store in {self.index_dir}: {exc}"
            ) from exc

        self._validate_loaded_state()

    def _check_provider_compatibility(
        self,
        provider_name: str,
        model_id: str,
        dimension: int | None = None,
        embedding_config: dict[str, Any] | None = None,
    ) -> None:
        if not self.meta:
            return
        stored_provider = self.meta.get("embedding_provider")
        stored_model = self.meta.get("model_id")
        stored_dim = self.meta.get("dimensions")
        stored_config = self.meta.get("embedding_config")

        if stored_provider != provider_name or stored_model != model_id:
            raise IncompatibleIndexError(
                f"Stored index uses ({stored_provider}, {stored_model}) but current provider is ({provider_name}, {model_id}). Explicit rebuild required."
            )
        if dimension is not None and stored_dim != dimension:
            raise IncompatibleIndexError(
                f"Stored index dimension is {stored_dim} but got {dimension}. Explicit rebuild required."
            )
        if embedding_config is not None and stored_config != embedding_config:
            raise IncompatibleIndexError(
                "Stored index embedding formatting configuration does not match current provider configuration. Explicit rebuild required."
            )

    def save(self) -> None:
        """Persist index.faiss, chunks.jsonl, id_mapping.json, and index_meta.json."""
        if self.index is None:
            raise VectorStoreError("Cannot save an uninitialized vector store.")
        self._validate_loaded_state()

        self.index_dir.mkdir(parents=True, exist_ok=True)
        faiss.write_index(self.index, str(self.index_path))

        ordered_records = [
            self.chunks_by_id[self.faiss_to_chunk_id[fid]]
            for fid in range(int(self.index.ntotal))
        ]
        with self.chunks_path.open("w", encoding="utf-8") as fh:
            for rec in ordered_records:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

        mapping_payload = {
            str(fid): cid for fid, cid in sorted(self.faiss_to_chunk_id.items())
        }
        self.mapping_path.write_text(
            json.dumps(mapping_payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        self.meta_path.write_text(
            json.dumps(self.meta, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    def add_chunks(
        self,
        chunks: Sequence[DocumentChunk],
        embedding_provider: BaseEmbeddingProvider,
    ) -> IndexUpsertSummary:
        """Embed and index new chunks, skipping duplicates by stable chunk_id."""
        if not chunks:
            total = len(self.chunks_by_id)
            return IndexUpsertSummary(added=0, skipped_duplicates=0, total_indexed=total)

        if self.index is None and self.exists():
            self.load()

        if self.index is not None:
            self._check_provider_compatibility(
                provider_name=embedding_provider.provider_name,
                model_id=embedding_provider.model_id,
                dimension=embedding_provider.get_configured_dimension(),
                embedding_config=embedding_provider.get_formatting_config(),
            )

        new_chunks: list[DocumentChunk] = []
        seen_in_batch: set[str] = set()
        skipped = 0

        for chunk in chunks:
            if chunk.chunk_id in self.chunks_by_id or chunk.chunk_id in seen_in_batch:
                skipped += 1
                continue
            seen_in_batch.add(chunk.chunk_id)
            new_chunks.append(chunk)

        if not new_chunks:
            return IndexUpsertSummary(
                added=0,
                skipped_duplicates=skipped,
                total_indexed=len(self.chunks_by_id),
            )

        titles = [c.metadata.get("section_title") for c in new_chunks]
        vectors = embedding_provider.embed_documents(
            [c.text for c in new_chunks],
            titles=titles,
        )
        expected_dim = int(self.index.d) if self.index is not None else int(vectors.shape[1])
        normalized = l2_normalize_vectors(vectors, expected_dimension=expected_dim)

        if self.index is not None:
            self._check_provider_compatibility(
                provider_name=embedding_provider.provider_name,
                model_id=embedding_provider.model_id,
                dimension=int(normalized.shape[1]),
                embedding_config=embedding_provider.get_formatting_config(),
            )
        else:
            self.index = faiss.IndexFlatIP(expected_dim)
            self.meta = {
                "index_type": "IndexFlatIP",
                "embedding_provider": embedding_provider.provider_name,
                "model_id": embedding_provider.model_id,
                "dimensions": expected_dim,
                "indexed_chunk_count": 0,
                "embedding_config": embedding_provider.get_formatting_config(),
            }

        start_fid = int(self.index.ntotal)
        self.index.add(normalized)

        for offset, chunk in enumerate(new_chunks):
            fid = start_fid + offset
            self.faiss_to_chunk_id[fid] = chunk.chunk_id
            self.chunks_by_id[chunk.chunk_id] = {
                "faiss_id": fid,
                "chunk_id": chunk.chunk_id,
                "text": chunk.text,
                "raw_text": chunk.raw_text,
                "metadata": chunk.metadata,
            }

        self.meta["indexed_chunk_count"] = int(self.index.ntotal)
        self.save()

        return IndexUpsertSummary(
            added=len(new_chunks),
            skipped_duplicates=skipped,
            total_indexed=int(self.index.ntotal),
        )

    def rebuild(
        self,
        chunks: Sequence[DocumentChunk],
        embedding_provider: BaseEmbeddingProvider,
    ) -> IndexUpsertSummary:
        """Explicitly discard any existing index state and rebuild from scratch."""
        self.index = None
        self.chunks_by_id = {}
        self.faiss_to_chunk_id = {}
        self.meta = {}
        for path in (
            self.index_path,
            self.chunks_path,
            self.mapping_path,
            self.meta_path,
        ):
            path.unlink(missing_ok=True)
        return self.add_chunks(chunks=chunks, embedding_provider=embedding_provider)

    def search(
        self,
        query: str,
        embedding_provider: BaseEmbeddingProvider,
        top_k: int = 5,
        knowledge_category: str | None = None,
    ) -> list[SearchResult]:
        """Search the persisted FAISS index and return top-k chunks with metadata."""
        if top_k <= 0:
            raise ValueError("top_k must be positive")

        if self.index is None:
            self.load()

        assert self.index is not None
        self._check_provider_compatibility(
            provider_name=embedding_provider.provider_name,
            model_id=embedding_provider.model_id,
            dimension=embedding_provider.get_configured_dimension(),
            embedding_config=embedding_provider.get_formatting_config(),
        )
        query_vec = embedding_provider.embed_query(query)
        if query_vec.ndim != 1:
            raise EmbeddingValidationError(
                f"Expected 1D query vector, got shape {query_vec.shape}."
            )

        normalized_q = l2_normalize_vectors(
            query_vec.reshape(1, -1),
            expected_dimension=int(self.index.d),
        )

        ntotal = int(self.index.ntotal)
        if ntotal == 0:
            return []

        search_k = min(ntotal, top_k * 3 if knowledge_category else top_k)
        scores, indices = self.index.search(normalized_q, search_k)

        results: list[SearchResult] = []
        for score, fid in zip(scores[0].tolist(), indices[0].tolist()):
            if fid < 0:
                continue
            cid = self.faiss_to_chunk_id.get(int(fid))
            if cid is None:
                raise VectorStoreCorruptionError(
                    f"Search returned unmapped FAISS ID {fid}."
                )
            record = self.chunks_by_id[cid]
            meta = record["metadata"]
            if knowledge_category and meta.get("knowledge_category") != knowledge_category:
                continue

            results.append(
                SearchResult(
                    faiss_id=int(fid),
                    chunk_id=cid,
                    score=float(score),
                    text=record["text"],
                    raw_text=record["raw_text"],
                    metadata=meta,
                )
            )
            if len(results) >= top_k:
                break

        return results
