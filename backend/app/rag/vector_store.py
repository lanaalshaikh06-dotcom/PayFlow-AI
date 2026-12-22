from __future__ import annotations

import json
import os
import shutil
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import faiss
import numpy as np

from app.rag.chunker import build_section_key, extract_policy_metadata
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


class StaleChunkConflictError(VectorStoreError):
    """Raised when add_chunks() would co-index conflicting versions of an existing section/policy."""


@dataclass(frozen=True)
class IndexUpsertSummary:
    """Summary returned after adding or rebuilding chunks in the FAISS store."""

    added: int
    skipped_duplicates: int
    total_indexed: int


@dataclass(frozen=True)
class StaleChunkReport:
    """Comparison between incoming chunks and the currently indexed chunks."""

    new_chunk_ids: tuple[str, ...]
    unchanged_chunk_ids: tuple[str, ...]
    stale_chunk_ids: tuple[str, ...]
    updated_section_keys: tuple[str, ...]
    removed_section_keys: tuple[str, ...]
    removed_source_paths: tuple[str, ...]
    reusable_chunk_ids: tuple[str, ...]


@dataclass(frozen=True)
class IndexSyncSummary:
    """Summary returned after synchronizing policy chunks with the FAISS store."""

    added: int
    unchanged: int
    removed: int
    skipped_duplicates: int
    updated_sections: int
    removed_sections: int
    removed_sources: int
    reused_vectors: int
    total_indexed: int


@dataclass(frozen=True)
class RecoverySummary:
    """Summary returned after inspecting/recovering any interrupted rebuild state."""

    recovered: bool
    action: str
    cleaned_paths: tuple[str, ...]


@dataclass(frozen=True)
class SearchResult:
    """Single retrieved chunk with similarity score and FAISS/chunk IDs."""

    faiss_id: int
    chunk_id: str
    score: float
    text: str
    raw_text: str
    metadata: dict[str, Any]


def _get_chunk_source(metadata: dict[str, Any]) -> str:
    return str(metadata.get("source_path") or metadata.get("source_filename") or "").strip()


def _get_chunk_policy_info(metadata: dict[str, Any]) -> tuple[str | None, str | None]:
    policy_id = metadata.get("policy_id")
    policy_version = metadata.get("policy_version")
    if policy_id is not None or policy_version is not None:
        return (
            str(policy_id) if policy_id is not None else None,
            str(policy_version) if policy_version is not None else None,
        )
    return extract_policy_metadata(
        str(metadata.get("section_title") or ""),
        metadata.get("heading_path") or (),
    )


def _get_chunk_section_key(metadata: dict[str, Any]) -> str:
    existing_key = metadata.get("section_key")
    if existing_key:
        return str(existing_key)
    policy_id, _ = _get_chunk_policy_info(metadata)
    return build_section_key(
        source_path=_get_chunk_source(metadata),
        knowledge_category=str(metadata.get("knowledge_category") or ""),
        section_number=str(metadata.get("section_number") or "0"),
        section_title=str(metadata.get("section_title") or ""),
        policy_id=policy_id,
    )


def _normalize_source_path(source: Path | str) -> str:
    return str(source).replace("\\", "/").strip()


def _deduplicate_chunks(
    chunks: Sequence[DocumentChunk],
) -> tuple[list[DocumentChunk], int]:
    unique: list[DocumentChunk] = []
    seen: set[str] = set()
    skipped = 0
    for chunk in chunks:
        if chunk.chunk_id in seen:
            skipped += 1
            continue
        seen.add(chunk.chunk_id)
        unique.append(chunk)
    return unique, skipped


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def _copy_file_atomic(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{dst.name}.",
        suffix=".tmp",
        dir=dst.parent,
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        shutil.copy2(src, tmp_path)
        os.replace(tmp_path, dst)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


class FaissVectorStore:
    """Persistent FAISS IndexFlatIP store with atomic rebuilds and stale-chunk management."""

    INDEX_FILENAME = "index.faiss"
    CHUNKS_FILENAME = "chunks.jsonl"
    MAPPING_FILENAME = "id_mapping.json"
    META_FILENAME = "index_meta.json"
    MANAGED_FILES = (
        INDEX_FILENAME,
        CHUNKS_FILENAME,
        MAPPING_FILENAME,
        META_FILENAME,
    )
    STATE_FILENAME = ".rebuild_state.json"
    STAGING_PREFIX = ".staging-"
    BACKUP_PREFIX = ".backup-"

    def __init__(self, index_dir: Path | str) -> None:
        self.index_dir = Path(index_dir).resolve()
        self.index_path = self.index_dir / self.INDEX_FILENAME
        self.chunks_path = self.index_dir / self.CHUNKS_FILENAME
        self.mapping_path = self.index_dir / self.MAPPING_FILENAME
        self.meta_path = self.index_dir / self.META_FILENAME
        self.state_path = self.index_dir / self.STATE_FILENAME

        self.index: faiss.IndexFlatIP | None = None
        self.chunks_by_id: dict[str, dict[str, Any]] = {}
        self.faiss_to_chunk_id: dict[int, str] = {}
        self.meta: dict[str, Any] = {}

    def exists(self) -> bool:
        return all((self.index_dir / name).is_file() for name in self.MANAGED_FILES)

    @staticmethod
    def _replace_file(src: Path, dst: Path) -> None:
        """Atomically replace dst with src on the same filesystem."""
        os.replace(src, dst)

    def _resolve_internal_subdir(self, name: str | None, expected_prefix: str) -> Path | None:
        if not name:
            return None
        candidate = (self.index_dir / name).resolve()
        if candidate.parent != self.index_dir or not candidate.name.startswith(expected_prefix):
            raise VectorStoreCorruptionError(
                f"Invalid rebuild manifest path entry: '{name}'."
            )
        return candidate

    def _cleanup_orphan_dirs(self) -> list[str]:
        if not self.index_dir.is_dir():
            return []
        cleaned: list[str] = []
        for entry in sorted(self.index_dir.iterdir()):
            if not entry.is_dir():
                continue
            if entry.name.startswith(self.STAGING_PREFIX) or entry.name.startswith(
                self.BACKUP_PREFIX
            ):
                shutil.rmtree(entry, ignore_errors=False)
                cleaned.append(entry.name)
        return cleaned

    @classmethod
    def _validate_state(
        cls,
        index: faiss.IndexFlatIP | None,
        meta: dict[str, Any],
        faiss_to_chunk_id: dict[int, str],
        chunks_by_id: dict[str, dict[str, Any]],
        *,
        expected_dim: int | None = None,
        validate_vectors: bool = False,
    ) -> None:
        if index is None:
            raise VectorStoreCorruptionError("FAISS index is not loaded.")

        ntotal = int(index.ntotal)
        dim = int(index.d)
        stored_dim = meta.get("dimensions")
        stored_count = meta.get("indexed_chunk_count")
        index_type = meta.get("index_type")

        if index_type is not None and index_type != "IndexFlatIP":
            raise VectorStoreCorruptionError(
                f"Unsupported index_type '{index_type}'; expected 'IndexFlatIP'."
            )
        if not isinstance(stored_dim, int) or isinstance(stored_dim, bool) or stored_dim <= 0:
            raise VectorStoreCorruptionError(
                f"Invalid index_meta.dimensions: {stored_dim!r}."
            )
        if stored_dim != dim:
            raise VectorStoreCorruptionError(
                f"Index dimension mismatch: index.d={dim}, index_meta.dimensions={stored_dim}."
            )
        if expected_dim is not None and dim != expected_dim:
            raise VectorStoreCorruptionError(
                f"Index dimension mismatch: expected {expected_dim}, got {dim}."
            )
        if stored_count != ntotal:
            raise VectorStoreCorruptionError(
                f"Index count mismatch: index.ntotal={ntotal}, index_meta.indexed_chunk_count={stored_count}."
            )
        if len(faiss_to_chunk_id) != ntotal:
            raise VectorStoreCorruptionError(
                f"ID mapping count ({len(faiss_to_chunk_id)}) does not match index.ntotal ({ntotal})."
            )
        if len(chunks_by_id) != ntotal:
            raise VectorStoreCorruptionError(
                f"Chunks count ({len(chunks_by_id)}) does not match index.ntotal ({ntotal})."
            )

        for fid in range(ntotal):
            if fid not in faiss_to_chunk_id:
                raise VectorStoreCorruptionError(
                    f"Missing FAISS ID {fid} in id_mapping.json."
                )
            cid = faiss_to_chunk_id[fid]
            if cid not in chunks_by_id:
                raise VectorStoreCorruptionError(
                    f"Mapped chunk_id '{cid}' for FAISS ID {fid} is missing from chunks.jsonl."
                )
            record = chunks_by_id[cid]
            if record.get("faiss_id") != fid:
                raise VectorStoreCorruptionError(
                    f"Inconsistent faiss_id in chunks.jsonl for chunk_id '{cid}': expected {fid}, got {record.get('faiss_id')}."
                )

        if validate_vectors and ntotal > 0:
            try:
                vecs = np.asarray(index.reconstruct_n(0, ntotal), dtype=np.float32)
            except Exception as exc:
                raise VectorStoreCorruptionError(
                    f"Failed to reconstruct vectors from FAISS index: {exc}"
                ) from exc
            if vecs.shape != (ntotal, dim):
                raise VectorStoreCorruptionError(
                    f"Reconstructed vector shape {vecs.shape} does not match ({ntotal}, {dim})."
                )
            if not np.all(np.isfinite(vecs)):
                raise VectorStoreCorruptionError(
                    "Persisted FAISS index contains NaN or infinite vector values."
                )
            norms = np.linalg.norm(vecs, axis=1)
            if not np.allclose(norms, 1.0, atol=1e-3):
                raise VectorStoreCorruptionError(
                    "Persisted FAISS index vectors are not L2-normalized."
                )

    @classmethod
    def _validate_store_dir(
        cls,
        target_dir: Path,
        *,
        expected_dim: int | None = None,
        validate_vectors: bool = True,
        require_full_meta: bool = False,
    ) -> tuple[faiss.IndexFlatIP, dict[str, Any], dict[int, str], dict[str, dict[str, Any]]]:
        missing = [name for name in cls.MANAGED_FILES if not (target_dir / name).is_file()]
        if missing:
            raise VectorStoreCorruptionError(
                f"Cannot load FAISS store from {target_dir}; missing file(s): {missing}."
            )

        try:
            index = faiss.read_index(str(target_dir / cls.INDEX_FILENAME))
            meta = json.loads((target_dir / cls.META_FILENAME).read_text(encoding="utf-8"))
            if not isinstance(meta, dict):
                raise VectorStoreCorruptionError("index_meta.json must contain a JSON object.")

            raw_mapping = json.loads(
                (target_dir / cls.MAPPING_FILENAME).read_text(encoding="utf-8")
            )
            if not isinstance(raw_mapping, dict):
                raise VectorStoreCorruptionError("id_mapping.json must contain a JSON object.")
            faiss_to_chunk_id = {int(k): str(v) for k, v in raw_mapping.items()}

            chunks_by_id: dict[str, dict[str, Any]] = {}
            with (target_dir / cls.CHUNKS_FILENAME).open("r", encoding="utf-8") as fh:
                for line_no, line in enumerate(fh, start=1):
                    stripped = line.strip()
                    if not stripped:
                        continue
                    record = json.loads(stripped)
                    if not isinstance(record, dict):
                        raise VectorStoreCorruptionError(
                            f"Record in chunks.jsonl at line {line_no} must be a JSON object."
                        )
                    cid = record.get("chunk_id")
                    if not cid:
                        raise VectorStoreCorruptionError(
                            f"Missing chunk_id in chunks.jsonl at line {line_no}."
                        )
                    if cid in chunks_by_id:
                        raise VectorStoreCorruptionError(
                            f"Duplicate chunk_id '{cid}' in chunks.jsonl."
                        )
                    chunks_by_id[cid] = record
        except VectorStoreCorruptionError:
            raise
        except Exception as exc:
            raise VectorStoreCorruptionError(
                f"Failed to parse persisted FAISS store in {target_dir}: {exc}"
            ) from exc

        if require_full_meta:
            required_meta = (
                "index_type",
                "embedding_provider",
                "model_id",
                "dimensions",
                "indexed_chunk_count",
                "embedding_config",
            )
            missing_meta = [k for k in required_meta if k not in meta]
            if missing_meta:
                raise VectorStoreCorruptionError(
                    f"Missing required metadata field(s) in index_meta.json: {missing_meta}."
                )

        cls._validate_state(
            index=index,
            meta=meta,
            faiss_to_chunk_id=faiss_to_chunk_id,
            chunks_by_id=chunks_by_id,
            expected_dim=expected_dim,
            validate_vectors=validate_vectors,
        )
        return index, meta, faiss_to_chunk_id, chunks_by_id

    def _validate_loaded_state(self) -> None:
        self._validate_state(
            index=self.index,
            meta=self.meta,
            faiss_to_chunk_id=self.faiss_to_chunk_id,
            chunks_by_id=self.chunks_by_id,
            validate_vectors=False,
        )

    def _rollback_from_backup(
        self,
        backup_dir: Path | None,
        had_existing_index: bool,
    ) -> str:
        if had_existing_index:
            if backup_dir is None or not backup_dir.is_dir():
                raise VectorStoreCorruptionError(
                    "Interrupted rebuild detected during activation, but backup directory is missing."
                )
            # Validate backup before restoring so we never overwrite with bad files
            self._validate_store_dir(backup_dir, validate_vectors=True)
            for name in self.MANAGED_FILES:
                _copy_file_atomic(backup_dir / name, self.index_dir / name)
            self._validate_store_dir(self.index_dir, validate_vectors=True)
            return "rolled_back"

        for name in self.MANAGED_FILES:
            (self.index_dir / name).unlink(missing_ok=True)
        return "cleaned_partial_new"

    def recover_interrupted_rebuild(self) -> RecoverySummary:
        """Recover safely from any interrupted rebuild/sync/save and remove temp dirs."""
        cleaned: list[str] = []

        if not self.index_dir.is_dir():
            return RecoverySummary(recovered=False, action="none", cleaned_paths=())

        if self.state_path.is_file():
            try:
                manifest = json.loads(self.state_path.read_text(encoding="utf-8"))
                if not isinstance(manifest, dict):
                    raise ValueError("manifest must be a JSON object")
            except Exception as exc:
                raise VectorStoreCorruptionError(
                    f"Corrupted rebuild state manifest ({self.STATE_FILENAME}): {exc}"
                ) from exc

            phase = manifest.get("phase")
            had_existing = bool(manifest.get("had_existing_index", False))
            staging_dir = self._resolve_internal_subdir(
                manifest.get("staging_dir"), self.STAGING_PREFIX
            )
            backup_dir = self._resolve_internal_subdir(
                manifest.get("backup_dir"), self.BACKUP_PREFIX
            )

            if phase == "preparing":
                action = "cleaned_preparing"
            elif phase == "activating":
                action = self._rollback_from_backup(backup_dir, had_existing)
            elif phase == "committed":
                self._validate_store_dir(self.index_dir, validate_vectors=True)
                action = "cleaned_committed"
            else:
                raise VectorStoreCorruptionError(
                    f"Unknown rebuild state phase in {self.STATE_FILENAME}: {phase!r}."
                )

            if staging_dir is not None and staging_dir.exists():
                shutil.rmtree(staging_dir, ignore_errors=False)
                cleaned.append(staging_dir.name)
            if backup_dir is not None and backup_dir.exists():
                shutil.rmtree(backup_dir, ignore_errors=False)
                cleaned.append(backup_dir.name)

            self.state_path.unlink(missing_ok=True)
            cleaned.append(self.STATE_FILENAME)
            cleaned.extend(self._cleanup_orphan_dirs())
            return RecoverySummary(
                recovered=True,
                action=action,
                cleaned_paths=tuple(cleaned),
            )

        orphan_dirs = self._cleanup_orphan_dirs()
        if orphan_dirs:
            return RecoverySummary(
                recovered=True,
                action="cleaned_orphans",
                cleaned_paths=tuple(orphan_dirs),
            )
        return RecoverySummary(recovered=False, action="none", cleaned_paths=())

    def load(self) -> None:
        """Recover any interrupted rebuild, then load and validate the live FAISS store."""
        self.recover_interrupted_rebuild()
        index, meta, mapping, chunks_by_id = self._validate_store_dir(
            self.index_dir,
            validate_vectors=False,
        )
        self.index = index
        self.meta = meta
        self.faiss_to_chunk_id = mapping
        self.chunks_by_id = chunks_by_id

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

    def _write_staging_bundle(
        self,
        staging_dir: Path,
        index: faiss.IndexFlatIP,
        meta: dict[str, Any],
        faiss_to_chunk_id: dict[int, str],
        chunks_by_id: dict[str, dict[str, Any]],
        *,
        expected_dim: int | None = None,
    ) -> None:
        self._validate_state(
            index=index,
            meta=meta,
            faiss_to_chunk_id=faiss_to_chunk_id,
            chunks_by_id=chunks_by_id,
            expected_dim=expected_dim,
            validate_vectors=True,
        )

        faiss.write_index(index, str(staging_dir / self.INDEX_FILENAME))

        ordered_records = [
            chunks_by_id[faiss_to_chunk_id[fid]] for fid in range(int(index.ntotal))
        ]
        chunks_file = staging_dir / self.CHUNKS_FILENAME
        with chunks_file.open("w", encoding="utf-8") as fh:
            for rec in ordered_records:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())

        mapping_payload = {
            str(fid): cid for fid, cid in sorted(faiss_to_chunk_id.items())
        }
        _write_json_atomic(staging_dir / self.MAPPING_FILENAME, mapping_payload)
        _write_json_atomic(staging_dir / self.META_FILENAME, meta)

        # Re-read and verify all staged artifacts before activation
        self._validate_store_dir(
            staging_dir,
            expected_dim=expected_dim,
            validate_vectors=True,
            require_full_meta=True,
        )

    def _commit_state_atomically(
        self,
        index: faiss.IndexFlatIP,
        meta: dict[str, Any],
        faiss_to_chunk_id: dict[int, str],
        chunks_by_id: dict[str, dict[str, Any]],
        *,
        expected_dim: int | None = None,
    ) -> None:
        self.index_dir.mkdir(parents=True, exist_ok=True)
        run_id = uuid.uuid4().hex[:12]
        staging_dir = self.index_dir / f"{self.STAGING_PREFIX}{run_id}"
        backup_dir: Path | None = None
        had_existing = self.exists()
        activating = False

        try:
            staging_dir.mkdir(parents=True, exist_ok=False)
            _write_json_atomic(
                self.state_path,
                {
                    "phase": "preparing",
                    "staging_dir": staging_dir.name,
                    "backup_dir": None,
                    "had_existing_index": had_existing,
                    "files": list(self.MANAGED_FILES),
                },
            )

            self._write_staging_bundle(
                staging_dir=staging_dir,
                index=index,
                meta=meta,
                faiss_to_chunk_id=faiss_to_chunk_id,
                chunks_by_id=chunks_by_id,
                expected_dim=expected_dim,
            )

            if had_existing:
                backup_dir = self.index_dir / f"{self.BACKUP_PREFIX}{run_id}"
                backup_dir.mkdir(parents=True, exist_ok=False)
                for name in self.MANAGED_FILES:
                    shutil.copy2(self.index_dir / name, backup_dir / name)
                self._validate_store_dir(backup_dir, validate_vectors=True)

            _write_json_atomic(
                self.state_path,
                {
                    "phase": "activating",
                    "staging_dir": staging_dir.name,
                    "backup_dir": backup_dir.name if backup_dir is not None else None,
                    "had_existing_index": had_existing,
                    "files": list(self.MANAGED_FILES),
                },
            )
            activating = True

            for name in self.MANAGED_FILES:
                self._replace_file(staging_dir / name, self.index_dir / name)

            # Final integrity verification on activated live files
            loaded_index, loaded_meta, loaded_mapping, loaded_chunks = (
                self._validate_store_dir(
                    self.index_dir,
                    expected_dim=expected_dim,
                    validate_vectors=True,
                    require_full_meta=True,
                )
            )

            _write_json_atomic(
                self.state_path,
                {
                    "phase": "committed",
                    "staging_dir": staging_dir.name,
                    "backup_dir": backup_dir.name if backup_dir is not None else None,
                    "had_existing_index": had_existing,
                    "files": list(self.MANAGED_FILES),
                },
            )

            if backup_dir is not None and backup_dir.exists():
                shutil.rmtree(backup_dir, ignore_errors=False)
            if staging_dir.exists():
                shutil.rmtree(staging_dir, ignore_errors=False)
            self.state_path.unlink(missing_ok=True)

            self.index = loaded_index
            self.meta = loaded_meta
            self.faiss_to_chunk_id = loaded_mapping
            self.chunks_by_id = loaded_chunks
        except Exception:
            if activating:
                self._rollback_from_backup(backup_dir, had_existing)
                if backup_dir is not None and backup_dir.exists():
                    shutil.rmtree(backup_dir, ignore_errors=False)
                if staging_dir.exists():
                    shutil.rmtree(staging_dir, ignore_errors=False)
                self.state_path.unlink(missing_ok=True)
            else:
                if backup_dir is not None and backup_dir.exists():
                    shutil.rmtree(backup_dir, ignore_errors=False)
                if staging_dir.exists():
                    shutil.rmtree(staging_dir, ignore_errors=False)
                self.state_path.unlink(missing_ok=True)
            raise

    def save(self) -> None:
        """Atomically persist index.faiss, chunks.jsonl, id_mapping.json, and index_meta.json."""
        if self.index is None:
            raise VectorStoreError("Cannot save an uninitialized vector store.")
        self._commit_state_atomically(
            index=self.index,
            meta=self.meta,
            faiss_to_chunk_id=self.faiss_to_chunk_id,
            chunks_by_id=self.chunks_by_id,
            expected_dim=int(self.index.d),
        )

    def _build_new_store_state(
        self,
        chunks: Sequence[DocumentChunk],
        embedding_provider: BaseEmbeddingProvider,
        *,
        reusable_vectors: dict[str, np.ndarray] | None = None,
        dimension_override: int | None = None,
    ) -> tuple[faiss.IndexFlatIP, dict[str, Any], dict[int, str], dict[str, dict[str, Any]], int]:
        reused = reusable_vectors or {}
        chunks_to_embed = [c for c in chunks if c.chunk_id not in reused]
        embedded_by_id: dict[str, np.ndarray] = {}

        if chunks_to_embed:
            titles = [c.metadata.get("section_title") for c in chunks_to_embed]
            raw_vectors = embedding_provider.embed_documents(
                [c.text for c in chunks_to_embed],
                titles=titles,
            )
            if raw_vectors.shape[0] != len(chunks_to_embed):
                raise EmbeddingValidationError(
                    f"Expected {len(chunks_to_embed)} embedding vector(s), got {raw_vectors.shape[0]}."
                )
            expected_dim = dimension_override or embedding_provider.get_configured_dimension()
            norm_vectors = l2_normalize_vectors(raw_vectors, expected_dimension=expected_dim)
            for idx, chunk in enumerate(chunks_to_embed):
                embedded_by_id[chunk.chunk_id] = norm_vectors[idx]

        dim: int | None = dimension_override
        if dim is None and embedded_by_id:
            dim = int(next(iter(embedded_by_id.values())).shape[0])
        if dim is None and reused:
            dim = int(next(iter(reused.values())).shape[0])
        if dim is None:
            dim = embedding_provider.get_configured_dimension()
        if dim is None or dim <= 0:
            raise VectorStoreError(
                "Unable to determine embedding dimension for an empty index."
            )

        new_index = faiss.IndexFlatIP(dim)
        new_mapping: dict[int, str] = {}
        new_chunks_by_id: dict[str, dict[str, Any]] = {}
        reused_count = 0

        if chunks:
            ordered_vecs: list[np.ndarray] = []
            for fid, chunk in enumerate(chunks):
                if chunk.chunk_id in reused:
                    vec = reused[chunk.chunk_id]
                    reused_count += 1
                else:
                    vec = embedded_by_id[chunk.chunk_id]
                ordered_vecs.append(vec.reshape(1, -1))
                new_mapping[fid] = chunk.chunk_id
                new_chunks_by_id[chunk.chunk_id] = {
                    "faiss_id": fid,
                    "chunk_id": chunk.chunk_id,
                    "text": chunk.text,
                    "raw_text": chunk.raw_text,
                    "metadata": dict(chunk.metadata),
                }

            matrix = l2_normalize_vectors(
                np.vstack(ordered_vecs).astype(np.float32),
                expected_dimension=dim,
            )
            new_index.add(matrix)

        new_meta: dict[str, Any] = {
            "index_type": "IndexFlatIP",
            "embedding_provider": embedding_provider.provider_name,
            "model_id": embedding_provider.model_id,
            "dimensions": dim,
            "indexed_chunk_count": int(new_index.ntotal),
            "embedding_config": embedding_provider.get_formatting_config(),
        }
        return new_index, new_meta, new_mapping, new_chunks_by_id, reused_count

    def _detect_add_conflicts(self, new_chunks: Sequence[DocumentChunk]) -> list[str]:
        if not self.chunks_by_id:
            return []

        existing_by_section: dict[str, list[dict[str, Any]]] = {}
        existing_by_policy: dict[tuple[str, str, str], list[dict[str, Any]]] = {}

        for record in self.chunks_by_id.values():
            meta = record.get("metadata") or {}
            sec_key = _get_chunk_section_key(meta)
            existing_by_section.setdefault(sec_key, []).append(meta)

            policy_id, _ = _get_chunk_policy_info(meta)
            if policy_id:
                pol_key = (
                    _get_chunk_source(meta),
                    str(meta.get("knowledge_category") or ""),
                    policy_id,
                )
                existing_by_policy.setdefault(pol_key, []).append(meta)

        conflicts: list[str] = []
        for chunk in new_chunks:
            meta = chunk.metadata
            sec_key = _get_chunk_section_key(meta)
            chunk_idx = meta.get("chunk_index")
            total_in_sec = meta.get("total_chunks_in_section")
            policy_id, policy_ver = _get_chunk_policy_info(meta)

            for existing_meta in existing_by_section.get(sec_key, []):
                if existing_meta.get("chunk_id") == chunk.chunk_id:
                    continue
                if existing_meta.get("chunk_index") == chunk_idx:
                    conflicts.append(
                        f"Section '{sec_key}' chunk_index {chunk_idx} conflicts with existing chunk '{existing_meta.get('chunk_id')}'."
                    )
                    break
                if (
                    total_in_sec is not None
                    and existing_meta.get("total_chunks_in_section") != total_in_sec
                ):
                    conflicts.append(
                        f"Section '{sec_key}' chunk count changed ({existing_meta.get('total_chunks_in_section')} -> {total_in_sec})."
                    )
                    break

            if policy_id:
                pol_key = (
                    _get_chunk_source(meta),
                    str(meta.get("knowledge_category") or ""),
                    policy_id,
                )
                for existing_meta in existing_by_policy.get(pol_key, []):
                    if existing_meta.get("chunk_id") == chunk.chunk_id:
                        continue
                    _, existing_ver = _get_chunk_policy_info(existing_meta)
                    if existing_ver != policy_ver:
                        conflicts.append(
                            f"Policy '{policy_id}' version mismatch ({existing_ver!r} vs {policy_ver!r})."
                        )
                        break

        return conflicts

    def detect_stale_chunks(
        self,
        chunks: Sequence[DocumentChunk],
        *,
        source_paths: Sequence[Path | str] | None = None,
        prune_missing_sources: bool = False,
    ) -> StaleChunkReport:
        """Compare incoming chunks against indexed chunks without modifying the store."""
        if self.index is None and self.exists():
            self.load()

        unique_chunks, _ = _deduplicate_chunks(chunks)
        incoming_by_id = {c.chunk_id: c for c in unique_chunks}
        incoming_sources = {_get_chunk_source(c.metadata) for c in unique_chunks}

        if source_paths is not None:
            managed_sources = {_normalize_source_path(p) for p in source_paths} | incoming_sources
        elif prune_missing_sources:
            managed_sources = {
                _get_chunk_source(r.get("metadata") or {})
                for r in self.chunks_by_id.values()
            } | incoming_sources
        else:
            managed_sources = incoming_sources

        existing_ids = set(self.chunks_by_id.keys())
        new_ids = tuple(
            c.chunk_id for c in unique_chunks if c.chunk_id not in existing_ids
        )
        unchanged_ids: list[str] = []
        stale_ids: list[str] = []

        incoming_sections_by_source: dict[str, set[str]] = {}
        existing_sections_by_source: dict[str, set[str]] = {}
        existing_sources: set[str] = set()

        for c in unique_chunks:
            src = _get_chunk_source(c.metadata)
            sec = _get_chunk_section_key(c.metadata)
            incoming_sections_by_source.setdefault(src, set()).add(sec)

        for cid, record in self.chunks_by_id.items():
            meta = record.get("metadata") or {}
            src = _get_chunk_source(meta)
            sec = _get_chunk_section_key(meta)
            existing_sources.add(src)
            existing_sections_by_source.setdefault(src, set()).add(sec)

            if src not in managed_sources:
                unchanged_ids.append(cid)
            elif cid in incoming_by_id:
                unchanged_ids.append(cid)
            else:
                stale_ids.append(cid)

        removed_sources = sorted(
            src for src in existing_sources if src in managed_sources and src not in incoming_sources
        )
        updated_sections: set[str] = set()
        removed_sections: set[str] = set()

        for cid in stale_ids:
            meta = self.chunks_by_id[cid].get("metadata") or {}
            src = _get_chunk_source(meta)
            sec = _get_chunk_section_key(meta)
            if src in removed_sources:
                removed_sections.add(sec)
            elif sec in incoming_sections_by_source.get(src, set()):
                updated_sections.add(sec)
            else:
                removed_sections.add(sec)

        return StaleChunkReport(
            new_chunk_ids=new_ids,
            unchanged_chunk_ids=tuple(unchanged_ids),
            stale_chunk_ids=tuple(stale_ids),
            updated_section_keys=tuple(sorted(updated_sections)),
            removed_section_keys=tuple(sorted(removed_sections)),
            removed_source_paths=tuple(removed_sources),
            reusable_chunk_ids=tuple(unchanged_ids),
        )

    def _extract_existing_vectors(self, chunk_ids: Sequence[str]) -> dict[str, np.ndarray]:
        if self.index is None or not chunk_ids:
            return {}
        vectors: dict[str, np.ndarray] = {}
        for cid in chunk_ids:
            record = self.chunks_by_id[cid]
            fid = int(record["faiss_id"])
            vec = np.asarray(self.index.reconstruct(fid), dtype=np.float32)
            vectors[cid] = vec
        return vectors

    def sync_chunks(
        self,
        chunks: Sequence[DocumentChunk],
        embedding_provider: BaseEmbeddingProvider,
        *,
        source_paths: Sequence[Path | str] | None = None,
        prune_missing_sources: bool = False,
        allow_empty: bool = False,
    ) -> IndexSyncSummary:
        """Synchronize chunks safely: reuse unchanged vectors, remove stale ones, and swap atomically."""
        self.recover_interrupted_rebuild()
        if self.index is None and self.exists():
            self.load()

        if self.index is not None:
            self._check_provider_compatibility(
                provider_name=embedding_provider.provider_name,
                model_id=embedding_provider.model_id,
                dimension=embedding_provider.get_configured_dimension(),
                embedding_config=embedding_provider.get_formatting_config(),
            )

        unique_chunks, skipped_duplicates = _deduplicate_chunks(chunks)
        incoming_by_id = {c.chunk_id: c for c in unique_chunks}
        incoming_sources = {_get_chunk_source(c.metadata) for c in unique_chunks}

        if source_paths is not None:
            managed_sources = {_normalize_source_path(p) for p in source_paths} | incoming_sources
        elif prune_missing_sources:
            managed_sources = {
                _get_chunk_source(r.get("metadata") or {})
                for r in self.chunks_by_id.values()
            } | incoming_sources
        else:
            managed_sources = incoming_sources

        report = self.detect_stale_chunks(
            unique_chunks,
            source_paths=source_paths,
            prune_missing_sources=prune_missing_sources,
        )

        # Preserve chunks from unmanaged sources in their existing order,
        # then append incoming chunks in deterministic order.
        final_chunks: list[DocumentChunk] = []
        if self.index is not None:
            for fid in range(int(self.index.ntotal)):
                cid = self.faiss_to_chunk_id[fid]
                record = self.chunks_by_id[cid]
                meta = record.get("metadata") or {}
                src = _get_chunk_source(meta)
                if src not in managed_sources:
                    final_chunks.append(
                        DocumentChunk(
                            chunk_id=cid,
                            text=record["text"],
                            raw_text=record["raw_text"],
                            metadata=dict(meta),
                        )
                    )
        final_chunks.extend(unique_chunks)

        if not final_chunks and not allow_empty:
            raise VectorStoreError(
                "Sync would leave the index empty; refusing to wipe existing index (pass allow_empty=True to override)."
            )

        # Fast no-op when nothing was added or removed and index is already valid
        if (
            self.index is not None
            and not report.new_chunk_ids
            and not report.stale_chunk_ids
        ):
            return IndexSyncSummary(
                added=0,
                unchanged=len(report.unchanged_chunk_ids),
                removed=0,
                skipped_duplicates=skipped_duplicates,
                updated_sections=0,
                removed_sections=0,
                removed_sources=0,
                reused_vectors=len(report.unchanged_chunk_ids),
                total_indexed=int(self.index.ntotal),
            )

        # Reuse exact vectors for unchanged chunks so unchanged policies aren't re-embedded
        reusable_vectors = self._extract_existing_vectors(report.reusable_chunk_ids)
        dim_override = int(self.index.d) if self.index is not None else None

        new_index, new_meta, new_mapping, new_chunks_by_id, reused_count = (
            self._build_new_store_state(
                chunks=final_chunks,
                embedding_provider=embedding_provider,
                reusable_vectors=reusable_vectors,
                dimension_override=dim_override,
            )
        )

        # Ensure metadata stays synced for unchanged incoming chunks
        for cid, incoming_chunk in incoming_by_id.items():
            if cid in new_chunks_by_id:
                new_chunks_by_id[cid]["metadata"] = dict(incoming_chunk.metadata)

        self._commit_state_atomically(
            index=new_index,
            meta=new_meta,
            faiss_to_chunk_id=new_mapping,
            chunks_by_id=new_chunks_by_id,
            expected_dim=int(new_index.d),
        )

        return IndexSyncSummary(
            added=len(report.new_chunk_ids),
            unchanged=len(report.unchanged_chunk_ids),
            removed=len(report.stale_chunk_ids),
            skipped_duplicates=skipped_duplicates,
            updated_sections=len(report.updated_section_keys),
            removed_sections=len(report.removed_section_keys),
            removed_sources=len(report.removed_source_paths),
            reused_vectors=reused_count,
            total_indexed=int(new_index.ntotal),
        )

    def add_chunks(
        self,
        chunks: Sequence[DocumentChunk],
        embedding_provider: BaseEmbeddingProvider,
    ) -> IndexUpsertSummary:
        """Embed and atomically append new chunks, rejecting conflicting policy versions."""
        self.recover_interrupted_rebuild()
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

        unique_chunks, dup_in_batch = _deduplicate_chunks(chunks)
        new_chunks: list[DocumentChunk] = []
        skipped = dup_in_batch

        for chunk in unique_chunks:
            if chunk.chunk_id in self.chunks_by_id:
                skipped += 1
                continue
            new_chunks.append(chunk)

        if not new_chunks:
            return IndexUpsertSummary(
                added=0,
                skipped_duplicates=skipped,
                total_indexed=len(self.chunks_by_id),
            )

        conflicts = self._detect_add_conflicts(new_chunks)
        if conflicts:
            raise StaleChunkConflictError(
                "Refusing to append conflicting policy/section chunks "
                f"({len(conflicts)} conflict(s)): {conflicts[0]} "
                "Use sync_chunks() or rebuild() to replace stale chunks safely."
            )

        existing_chunks: list[DocumentChunk] = []
        reusable_vectors: dict[str, np.ndarray] = {}
        dim_override: int | None = None

        if self.index is not None:
            dim_override = int(self.index.d)
            for fid in range(int(self.index.ntotal)):
                cid = self.faiss_to_chunk_id[fid]
                record = self.chunks_by_id[cid]
                existing_chunks.append(
                    DocumentChunk(
                        chunk_id=cid,
                        text=record["text"],
                        raw_text=record["raw_text"],
                        metadata=dict(record["metadata"]),
                    )
                )
            reusable_vectors = self._extract_existing_vectors(
                [c.chunk_id for c in existing_chunks]
            )

        combined = existing_chunks + new_chunks
        new_index, new_meta, new_mapping, new_chunks_by_id, _ = (
            self._build_new_store_state(
                chunks=combined,
                embedding_provider=embedding_provider,
                reusable_vectors=reusable_vectors,
                dimension_override=dim_override,
            )
        )

        self._commit_state_atomically(
            index=new_index,
            meta=new_meta,
            faiss_to_chunk_id=new_mapping,
            chunks_by_id=new_chunks_by_id,
            expected_dim=int(new_index.d),
        )

        return IndexUpsertSummary(
            added=len(new_chunks),
            skipped_duplicates=skipped,
            total_indexed=int(new_index.ntotal),
        )

    def rebuild(
        self,
        chunks: Sequence[DocumentChunk],
        embedding_provider: BaseEmbeddingProvider,
    ) -> IndexUpsertSummary:
        """Atomically build and validate a replacement index, preserving the old index on failure."""
        self.recover_interrupted_rebuild()
        unique_chunks, skipped = _deduplicate_chunks(chunks)
        if not unique_chunks:
            raise VectorStoreError(
                "Cannot rebuild index with no chunks; refusing to overwrite existing index."
            )

        new_index, new_meta, new_mapping, new_chunks_by_id, _ = (
            self._build_new_store_state(
                chunks=unique_chunks,
                embedding_provider=embedding_provider,
                reusable_vectors=None,
                dimension_override=embedding_provider.get_configured_dimension(),
            )
        )

        self._commit_state_atomically(
            index=new_index,
            meta=new_meta,
            faiss_to_chunk_id=new_mapping,
            chunks_by_id=new_chunks_by_id,
            expected_dim=int(new_index.d),
        )

        return IndexUpsertSummary(
            added=len(unique_chunks),
            skipped_duplicates=skipped,
            total_indexed=int(new_index.ntotal),
        )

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
