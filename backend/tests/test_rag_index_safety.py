from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from pydantic import ValidationError

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
SPEC_PATH = REPO_ROOT / "docs" / "business_specification.md"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import RagSettings  # noqa: E402
from app.rag import (  # noqa: E402
    DocumentChunk,
    EmbeddingAPIError,
    FaissVectorStore,
    IncompatibleIndexError,
    MockEmbeddingProvider,
    StaleChunkConflictError,
    VectorStoreCorruptionError,
    VectorStoreError,
    chunk_document,
    ingest_markdown_file,
    load_markdown_document,
)


class _TrackingMockEmbeddingProvider(MockEmbeddingProvider):
    def __init__(
        self,
        dimension: int = 64,
        model_id: str = "mock-multilingual-v1",
        fail_on_call: bool = False,
    ) -> None:
        super().__init__(dimension=dimension, model_id=model_id)
        self.fail_on_call = fail_on_call
        self.embedded_doc_texts: list[str] = []
        self.embed_doc_calls = 0

    def embed_documents(self, texts, titles=None):  # type: ignore[override]
        self.embed_doc_calls += 1
        if self.fail_on_call:
            raise EmbeddingAPIError("Simulated embedding API failure during rebuild")
        self.embedded_doc_texts.extend(texts)
        return super().embed_documents(texts, titles=titles)


def _load_policy_chunks(file_path: Path, repo_root: Path) -> list[DocumentChunk]:
    doc = load_markdown_document(
        file_path=file_path,
        repo_root=repo_root,
        category_classifier=lambda _sec: "business_policy",
    )
    return chunk_document(doc)


def _sample_policy_v1() -> str:
    return (
        "# PayFlow Wallet Policies\n\n"
        "# 1. [POL-OVERVIEW v1.0] Company Overview\n\n"
        "## 1.1 [POL-OVERVIEW-1] Services\n\n"
        "PayFlow Wallet offers digital wallet management and internal transfers.\n\n"
        "# 2. [POL-FEES v1.0] Fees & Limits Policy\n\n"
        "## 2.1 [POL-FEES-1] Transaction limits\n\n"
        "Maximum single wallet transfer: $500.\n\n"
        "## 2.2 [POL-FEES-2] Transaction fees\n\n"
        "Internal wallet transfer: $0.50. Top-up is free.\n\n"
        "## 2.3 [POL-FEES-3] Subscription prices\n\n"
        "Subscription prices are set by the external merchant.\n"
    )


def _sample_policy_v2_updated_and_deleted() -> str:
    return (
        "# PayFlow Wallet Policies\n\n"
        "# 1. [POL-OVERVIEW v1.0] Company Overview\n\n"
        "## 1.1 [POL-OVERVIEW-1] Services\n\n"
        "PayFlow Wallet offers digital wallet management and internal transfers.\n\n"
        "# 2. [POL-FEES v2.0] Fees & Limits Policy\n\n"
        "## 2.1 [POL-FEES-1] Transaction limits\n\n"
        "Maximum single wallet transfer: $750.\n\n"
        "## 2.2 [POL-FEES-2] Transaction fees\n\n"
        "Internal wallet transfer: $1.25. Top-up is free.\n"
    )


class TestRagConfigValidation(unittest.TestCase):
    def test_embedding_dimension_handles_empty_env_and_invalid_values(self) -> None:
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("EMBEDDING_DIMENSION", None)
            cfg_unset = RagSettings(_env_file=None)
            self.assertIsNone(cfg_unset.embedding_dimension)

        with patch.dict(os.environ, {"EMBEDDING_DIMENSION": ""}, clear=False):
            cfg_empty = RagSettings(_env_file=None)
            self.assertIsNone(cfg_empty.embedding_dimension)

        with patch.dict(os.environ, {"EMBEDDING_DIMENSION": "   "}, clear=False):
            cfg_spaces = RagSettings(_env_file=None)
            self.assertIsNone(cfg_spaces.embedding_dimension)

        with patch.dict(os.environ, {"EMBEDDING_DIMENSION": " 768 "}, clear=False):
            cfg_valid = RagSettings(_env_file=None)
            self.assertEqual(cfg_valid.embedding_dimension, 768)

        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / ".env"
            env_file.write_text("EMBEDDING_DIMENSION=\n", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("EMBEDDING_DIMENSION", None)
                cfg_dotenv = RagSettings(_env_file=str(env_file))
                self.assertIsNone(cfg_dotenv.embedding_dimension)

        for invalid in ("abc", "0", "-16", True, False):
            with self.assertRaises(ValidationError):
                RagSettings(_env_file=None, EMBEDDING_DIMENSION=invalid)  # type: ignore[arg-type]


class TestRagIndexSafetyAndSync(unittest.TestCase):
    def test_unnumbered_subsections_have_distinct_section_keys(self) -> None:
        chunks = ingest_markdown_file(SPEC_PATH, repo_root=REPO_ROOT)
        s62 = [c for c in chunks if c.metadata["section_number"] == "6.2"]
        titles = {c.metadata["section_title"] for c in s62}
        keys = {c.metadata["section_key"] for c in s62}
        self.assertIn("Priority 1 – Critical", titles)
        self.assertIn("Priority 2 – High", titles)
        self.assertIn("Priority 3 – Normal", titles)
        self.assertEqual(len(titles), len(keys))

    def test_policy_updates_deletions_and_vector_reuse(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            kb_dir = root / "kb"
            idx_dir = root / "indexes"
            kb_dir.mkdir()

            en_file = kb_dir / "policies_en.md"
            ar_file = kb_dir / "policies_ar.md"
            old_file = kb_dir / "legacy_policy.md"

            en_file.write_text(_sample_policy_v1(), encoding="utf-8")
            ar_file.write_text(
                "# 1. [POL-AR v1.0] سياسة المحفظة\n\n"
                "## 1.1 [POL-AR-1] الرسوم\n\n"
                "رسوم التحويل الداخلي: 0.50 دولار.\n",
                encoding="utf-8",
            )
            old_file.write_text(
                "# 1. [POL-OLD v1.0] Deprecated Policy\n\n"
                "## 1.1 [POL-OLD-1] Deprecated rule\n\n"
                "Legacy promotional bonus rate is 9%.\n",
                encoding="utf-8",
            )

            en_v1 = _load_policy_chunks(en_file, root)
            ar_chunks = _load_policy_chunks(ar_file, root)
            old_chunks = _load_policy_chunks(old_file, root)

            # Verify policy metadata extracted accurately
            fees2_v1 = next(c for c in en_v1 if c.metadata["policy_id"] == "POL-FEES-2")
            self.assertEqual(fees2_v1.metadata["policy_version"], "v1.0")

            provider = _TrackingMockEmbeddingProvider(dimension=64)
            store = FaissVectorStore(idx_dir)
            initial = store.sync_chunks(en_v1 + ar_chunks + old_chunks, provider)
            self.assertEqual(initial.added, 6)
            self.assertEqual(initial.removed, 0)
            self.assertEqual(initial.total_indexed, 6)

            # Update policies_en.md (v1.0 -> v2.0, changed fees/limits, deleted POL-FEES-3)
            en_file.write_text(_sample_policy_v2_updated_and_deleted(), encoding="utf-8")
            en_v2 = _load_policy_chunks(en_file, root)
            fees2_v2 = next(c for c in en_v2 if c.metadata["policy_id"] == "POL-FEES-2")
            self.assertEqual(fees2_v2.metadata["policy_version"], "v2.0")
            # Logical section_key remains stable across version bumps
            self.assertEqual(fees2_v1.metadata["section_key"], fees2_v2.metadata["section_key"])

            # Inspect stale chunks before modifying index
            report = store.detect_stale_chunks(en_v2)
            self.assertEqual(len(report.new_chunk_ids), 2)
            self.assertEqual(len(report.stale_chunk_ids), 3)  # POL-FEES-1, 2, 3 (v1.0)
            self.assertEqual(len(report.updated_section_keys), 2)
            self.assertEqual(len(report.removed_section_keys), 1)
            self.assertEqual(report.removed_source_paths, ())

            # Sync ONLY policies_en.md: Arabic and legacy files stay untouched, unchanged chunks reused
            provider.embedded_doc_texts.clear()
            sync_en = store.sync_chunks(en_v2, provider)
            self.assertEqual(sync_en.added, 2)
            self.assertEqual(sync_en.removed, 3)
            self.assertEqual(sync_en.unchanged, 3)  # OVERVIEW + AR + LEGACY
            self.assertEqual(sync_en.reused_vectors, 3)
            self.assertEqual(sync_en.updated_sections, 2)
            self.assertEqual(sync_en.removed_sections, 1)
            self.assertEqual(sync_en.total_indexed, 5)
            # Only the 2 changed chunks should have been re-embedded
            self.assertEqual(len(provider.embedded_doc_texts), 2)

            # Old v1.0 values and deleted POL-FEES-3 must NEVER be retrieved
            all_texts = "\n".join(r["text"] for r in store.chunks_by_id.values())
            self.assertNotIn("$0.50.", all_texts)
            self.assertNotIn("$500.", all_texts)
            self.assertNotIn("POL-FEES-3", all_texts)
            self.assertIn("$1.25", all_texts)
            self.assertIn("$750", all_texts)
            self.assertIn("POL-AR-1", all_texts)

            results = store.search("Internal wallet transfer fee", provider, top_k=5)
            self.assertTrue(any("$1.25" in r.raw_text for r in results))
            self.assertFalse(any("$0.50" in r.raw_text for r in results if "POL-FEES-2" in r.text))

            # Repeat sync is a clean no-op with zero embedding calls
            provider.embed_doc_calls = 0
            noop = store.sync_chunks(en_v2, provider)
            self.assertEqual(noop.added, 0)
            self.assertEqual(noop.removed, 0)
            self.assertEqual(provider.embed_doc_calls, 0)

            # Remove entire legacy_policy.md via prune_missing_sources=True
            prune_summary = store.sync_chunks(
                en_v2 + ar_chunks,
                provider,
                prune_missing_sources=True,
            )
            self.assertEqual(prune_summary.removed, 1)
            self.assertEqual(prune_summary.removed_sources, 1)
            self.assertEqual(prune_summary.total_indexed, 4)
            self.assertFalse(
                any("POL-OLD-1" in r["text"] for r in store.chunks_by_id.values())
            )

    def test_sync_removes_deleted_source_via_explicit_source_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            kb_dir = root / "kb"
            idx_dir = root / "indexes"
            kb_dir.mkdir()

            f1 = kb_dir / "p1.md"
            f2 = kb_dir / "p2.md"
            f1.write_text("# 1. [POL-A v1.0] A\n\n## 1.1 [POL-A-1] Rule A\n\nRule A text.\n", encoding="utf-8")
            f2.write_text("# 1. [POL-B v1.0] B\n\n## 1.1 [POL-B-1] Rule B\n\nRule B text.\n", encoding="utf-8")

            c1 = _load_policy_chunks(f1, root)
            c2 = _load_policy_chunks(f2, root)
            provider = _TrackingMockEmbeddingProvider(dimension=32)

            store = FaissVectorStore(idx_dir)
            store.sync_chunks(c1 + c2, provider)
            self.assertEqual(store.meta["indexed_chunk_count"], 2)

            # Explicitly mark kb/p2.md as managed with 0 incoming chunks
            summary = store.sync_chunks(
                [],
                provider,
                source_paths=["kb/p2.md"],
            )
            self.assertEqual(summary.removed, 1)
            self.assertEqual(summary.removed_sources, 1)
            self.assertEqual(summary.total_indexed, 1)
            self.assertIn(c1[0].chunk_id, store.chunks_by_id)
            self.assertNotIn(c2[0].chunk_id, store.chunks_by_id)

    def test_add_chunks_blocks_conflicting_versions_and_allows_incremental_section(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            kb_dir = root / "kb"
            idx_dir = root / "indexes"
            kb_dir.mkdir()

            en_file = kb_dir / "policies_en.md"
            en_file.write_text(_sample_policy_v1(), encoding="utf-8")
            v1_chunks = _load_policy_chunks(en_file, root)

            en_file.write_text(_sample_policy_v2_updated_and_deleted(), encoding="utf-8")
            v2_chunks = _load_policy_chunks(en_file, root)

            provider = MockEmbeddingProvider(dimension=32)
            store = FaissVectorStore(idx_dir)
            store.add_chunks(v1_chunks, provider)

            # Trying to append v2 chunks on top of v1 chunks must be rejected
            fees2_v2 = next(c for c in v2_chunks if c.metadata["policy_id"] == "POL-FEES-2")
            with self.assertRaises(StaleChunkConflictError):
                store.add_chunks([fees2_v2], provider)

            # Store remains completely intact with original v1 chunks
            self.assertEqual(len(store.chunks_by_id), len(v1_chunks))

            # Incremental add of distinct chunk_index values from the SAME section/version works
            inc_dir = root / "inc_indexes"
            inc_store = FaissVectorStore(inc_dir)
            c0 = DocumentChunk(
                chunk_id="doc__s1__c000__aaaa1111",
                text="Section 1 part 0",
                raw_text="part 0",
                metadata={
                    "chunk_id": "doc__s1__c000__aaaa1111",
                    "source_path": "kb/doc.md",
                    "source_filename": "doc.md",
                    "knowledge_category": "business_policy",
                    "section_number": "1",
                    "section_title": "Section 1",
                    "section_key": "kb/doc.md::business_policy::s1::Section 1",
                    "policy_id": "POL-X-1",
                    "policy_version": "v1.0",
                    "chunk_index": 0,
                    "total_chunks_in_section": 2,
                },
            )
            c1 = DocumentChunk(
                chunk_id="doc__s1__c001__bbbb2222",
                text="Section 1 part 1",
                raw_text="part 1",
                metadata={
                    "chunk_id": "doc__s1__c001__bbbb2222",
                    "source_path": "kb/doc.md",
                    "source_filename": "doc.md",
                    "knowledge_category": "business_policy",
                    "section_number": "1",
                    "section_title": "Section 1",
                    "section_key": "kb/doc.md::business_policy::s1::Section 1",
                    "policy_id": "POL-X-1",
                    "policy_version": "v1.0",
                    "chunk_index": 1,
                    "total_chunks_in_section": 2,
                },
            )
            inc_store.add_chunks([c0], provider)
            inc_store.add_chunks([c1], provider)
            self.assertEqual(len(inc_store.chunks_by_id), 2)

    def test_failed_rebuild_preserves_existing_working_index(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            kb_dir = root / "kb"
            idx_dir = root / "indexes"
            kb_dir.mkdir()

            en_file = kb_dir / "policies_en.md"
            en_file.write_text(_sample_policy_v1(), encoding="utf-8")
            v1_chunks = _load_policy_chunks(en_file, root)

            en_file.write_text(_sample_policy_v2_updated_and_deleted(), encoding="utf-8")
            v2_chunks = _load_policy_chunks(en_file, root)

            good_provider = _TrackingMockEmbeddingProvider(dimension=64, model_id="mock-v1")
            failing_new_model = _TrackingMockEmbeddingProvider(
                dimension=32, model_id="mock-v2", fail_on_call=True
            )

            store = FaissVectorStore(idx_dir)
            store.rebuild(v1_chunks, good_provider)
            before_ids = set(store.chunks_by_id.keys())
            before_meta = dict(store.meta)

            # Empty rebuild refused
            with self.assertRaises(VectorStoreError):
                store.rebuild([], good_provider)

            # Empty wipe via sync refused unless allow_empty=True
            with self.assertRaises(VectorStoreError):
                store.sync_chunks([], good_provider, prune_missing_sources=True)

            # Failed embedding during rebuild with incompatible model preserves old index completely
            with self.assertRaises(EmbeddingAPIError):
                store.rebuild(v2_chunks, failing_new_model)

            self.assertEqual(set(store.chunks_by_id.keys()), before_ids)
            self.assertEqual(store.meta, before_meta)

            # Fresh reload from disk confirms old working index is intact and searchable
            reloaded = FaissVectorStore(idx_dir)
            reloaded.load()
            self.assertEqual(set(reloaded.chunks_by_id.keys()), before_ids)
            self.assertEqual(reloaded.meta["model_id"], "mock-v1")
            self.assertEqual(reloaded.meta["dimensions"], 64)
            results = reloaded.search("Internal wallet transfer $0.50 fee", good_provider, top_k=2)
            self.assertGreater(len(results), 0)
            self.assertTrue(any("$0.50" in r.raw_text for r in results))

            # No leftover temp artifacts
            leftover = [
                p.name
                for p in idx_dir.iterdir()
                if p.name.startswith((".staging-", ".backup-", ".rebuild_state"))
            ]
            self.assertEqual(leftover, [])

    def test_mid_swap_failure_rolls_back_to_previous_working_index(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            kb_dir = root / "kb"
            idx_dir = root / "indexes"
            kb_dir.mkdir()

            en_file = kb_dir / "policies_en.md"
            en_file.write_text(_sample_policy_v1(), encoding="utf-8")
            v1_chunks = _load_policy_chunks(en_file, root)

            en_file.write_text(_sample_policy_v2_updated_and_deleted(), encoding="utf-8")
            v2_chunks = _load_policy_chunks(en_file, root)

            provider_v1 = MockEmbeddingProvider(dimension=64, model_id="mock-v1")
            provider_v2 = MockEmbeddingProvider(dimension=32, model_id="mock-v2")

            store = FaissVectorStore(idx_dir)
            store.rebuild(v1_chunks, provider_v1)
            original_ids = set(store.chunks_by_id.keys())

            replace_calls = 0
            real_replace = store._replace_file

            def _flaky_replace(src: Path, dst: Path) -> None:
                nonlocal replace_calls
                replace_calls += 1
                if replace_calls == 3:
                    raise OSError("Simulated crash mid-swap")
                real_replace(src, dst)

            with patch.object(store, "_replace_file", side_effect=_flaky_replace):
                with self.assertRaises(OSError):
                    store.rebuild(v2_chunks, provider_v2)

            # Live disk index must have rolled back cleanly to v1
            recovered = FaissVectorStore(idx_dir)
            recovered.load()
            self.assertEqual(recovered.meta["model_id"], "mock-v1")
            self.assertEqual(recovered.meta["dimensions"], 64)
            self.assertEqual(set(recovered.chunks_by_id.keys()), original_ids)
            results = recovered.search("Internal wallet transfer $0.50 fee", provider_v1, top_k=2)
            self.assertTrue(any("$0.50" in r.raw_text for r in results))

    def test_interrupted_rebuild_recovery_across_phases_and_safety_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            kb_dir = root / "kb"
            idx_dir = root / "indexes"
            kb_dir.mkdir()

            en_file = kb_dir / "policies_en.md"
            en_file.write_text(_sample_policy_v1(), encoding="utf-8")
            v1_chunks = _load_policy_chunks(en_file, root)

            provider = MockEmbeddingProvider(dimension=64, model_id="mock-v1")
            store = FaissVectorStore(idx_dir)
            store.rebuild(v1_chunks, provider)
            v1_ids = set(store.chunks_by_id.keys())

            # 1. Interrupted during 'preparing' phase
            staging = idx_dir / ".staging-testprep"
            staging.mkdir()
            (staging / "index.faiss").write_bytes(b"partial")
            store.state_path.write_text(
                json.dumps(
                    {
                        "phase": "preparing",
                        "staging_dir": staging.name,
                        "backup_dir": None,
                        "had_existing_index": True,
                        "files": list(store.MANAGED_FILES),
                    }
                ),
                encoding="utf-8",
            )
            rec_prep = store.recover_interrupted_rebuild()
            self.assertTrue(rec_prep.recovered)
            self.assertEqual(rec_prep.action, "cleaned_preparing")
            self.assertFalse(staging.exists())
            self.assertFalse(store.state_path.exists())

            # 2. Interrupted during 'activating' phase (live files partially corrupted, backup intact)
            backup = idx_dir / ".backup-testact"
            staging_act = idx_dir / ".staging-testact"
            backup.mkdir()
            staging_act.mkdir()
            for name in store.MANAGED_FILES:
                shutil.copy2(idx_dir / name, backup / name)
            # Corrupt one live file to simulate partial replacement before process kill
            (idx_dir / "index_meta.json").write_text("{corrupt", encoding="utf-8")
            store.state_path.write_text(
                json.dumps(
                    {
                        "phase": "activating",
                        "staging_dir": staging_act.name,
                        "backup_dir": backup.name,
                        "had_existing_index": True,
                        "files": list(store.MANAGED_FILES),
                    }
                ),
                encoding="utf-8",
            )

            fresh = FaissVectorStore(idx_dir)
            fresh.load()  # Automatically recovers from backup
            self.assertEqual(set(fresh.chunks_by_id.keys()), v1_ids)
            self.assertFalse(backup.exists())
            self.assertFalse(staging_act.exists())
            self.assertFalse(fresh.state_path.exists())

            # 3. Interrupted during 'committed' phase cleans leftover dirs without reverting
            backup_c = idx_dir / ".backup-testcommit"
            backup_c.mkdir()
            store.state_path.write_text(
                json.dumps(
                    {
                        "phase": "committed",
                        "staging_dir": None,
                        "backup_dir": backup_c.name,
                        "had_existing_index": True,
                        "files": list(store.MANAGED_FILES),
                    }
                ),
                encoding="utf-8",
            )
            rec_commit = fresh.recover_interrupted_rebuild()
            self.assertTrue(rec_commit.recovered)
            self.assertEqual(rec_commit.action, "cleaned_committed")
            self.assertFalse(backup_c.exists())

            # 4. Path traversal inside manifest is rejected safely
            store.state_path.write_text(
                json.dumps(
                    {
                        "phase": "preparing",
                        "staging_dir": "../outside",
                        "backup_dir": None,
                        "had_existing_index": True,
                        "files": list(store.MANAGED_FILES),
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(VectorStoreCorruptionError):
                fresh.recover_interrupted_rebuild()
            store.state_path.unlink(missing_ok=True)

            # 5. Missing backup during 'activating' fails safely without wiping live index
            store.state_path.write_text(
                json.dumps(
                    {
                        "phase": "activating",
                        "staging_dir": None,
                        "backup_dir": ".backup-missing",
                        "had_existing_index": True,
                        "files": list(store.MANAGED_FILES),
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(VectorStoreCorruptionError):
                fresh.recover_interrupted_rebuild()
            self.assertTrue(fresh.exists())

    def test_sync_rejects_incompatible_model_and_preserves_index(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            kb_dir = root / "kb"
            idx_dir = root / "indexes"
            kb_dir.mkdir()

            en_file = kb_dir / "policies_en.md"
            en_file.write_text(_sample_policy_v1(), encoding="utf-8")
            v1_chunks = _load_policy_chunks(en_file, root)

            provider_v1 = MockEmbeddingProvider(dimension=64, model_id="mock-v1")
            provider_v2 = MockEmbeddingProvider(dimension=64, model_id="mock-v2")

            store = FaissVectorStore(idx_dir)
            store.sync_chunks(v1_chunks, provider_v1)

            with self.assertRaises(IncompatibleIndexError):
                store.sync_chunks(v1_chunks, provider_v2)

            # Explicit rebuild succeeds with new model
            rebuilt = store.rebuild(v1_chunks, provider_v2)
            self.assertEqual(rebuilt.total_indexed, len(v1_chunks))
            self.assertEqual(store.meta["model_id"], "mock-v2")
            self.assertIn("embedding_config", store.meta)

    def test_legacy_chunks_without_section_key_sync_safely(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            kb_dir = root / "kb"
            idx_dir = root / "indexes"
            kb_dir.mkdir()

            en_file = kb_dir / "policies_en.md"
            en_file.write_text(_sample_policy_v1(), encoding="utf-8")
            v1_chunks = _load_policy_chunks(en_file, root)

            # Strip new optional metadata keys to simulate an index built before this change
            legacy_chunks = []
            for c in v1_chunks:
                old_meta = {
                    k: v
                    for k, v in c.metadata.items()
                    if k not in ("section_key", "policy_id", "policy_version")
                }
                legacy_chunks.append(
                    DocumentChunk(
                        chunk_id=c.chunk_id,
                        text=c.text,
                        raw_text=c.raw_text,
                        metadata=old_meta,
                    )
                )

            provider = _TrackingMockEmbeddingProvider(dimension=64)
            store = FaissVectorStore(idx_dir)
            store.add_chunks(legacy_chunks, provider)

            en_file.write_text(_sample_policy_v2_updated_and_deleted(), encoding="utf-8")
            v2_chunks = _load_policy_chunks(en_file, root)

            provider.embedded_doc_texts.clear()
            summary = store.sync_chunks(v2_chunks, provider)
            self.assertEqual(summary.added, 2)
            self.assertEqual(summary.removed, 3)
            self.assertEqual(summary.unchanged, 1)
            self.assertEqual(summary.reused_vectors, 1)
            self.assertEqual(summary.total_indexed, 3)
