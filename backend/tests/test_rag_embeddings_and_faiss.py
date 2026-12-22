from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import RagSettings  # noqa: E402
from app.rag import (  # noqa: E402
    EmbeddingAPIError,
    EmbeddingConfigurationError,
    EmbeddingValidationError,
    FaissVectorStore,
    GeminiEmbeddingProvider,
    IncompatibleIndexError,
    MockEmbeddingProvider,
    VectorStoreCorruptionError,
    l2_normalize_vectors,
    load_payflow_kb_chunks,
)


class _FakeGeminiModels:
    def __init__(self, dim: int = 8, fail_first_n: int = 0) -> None:
        self.dim = dim
        self.fail_first_n = fail_first_n
        self.calls: list[dict[str, object]] = []

    def embed_content(self, model: str, contents: list[str], config: object) -> object:
        self.calls.append({"model": model, "contents": contents, "config": config})
        if self.fail_first_n > 0:
            self.fail_first_n -= 1
            raise RuntimeError("transient 503 error")

        embeddings = []
        for idx, text in enumerate(contents):
            vec = [float((len(text) + idx + i) % 7 + 1) for i in range(self.dim)]
            embeddings.append(SimpleNamespace(values=vec))
        return SimpleNamespace(embeddings=embeddings)


class TestRagEmbeddingsAndFaiss(unittest.TestCase):
    def test_bilingual_kb_loads_en_ar_and_separates_policies(self) -> None:
        chunks = load_payflow_kb_chunks()
        en_policy = [
            c
            for c in chunks
            if c.metadata["source_filename"] == "policies_en.md"
        ]
        ar_policy = [
            c
            for c in chunks
            if c.metadata["source_filename"] == "policies_ar.md"
        ]

        self.assertGreater(len(en_policy), 0)
        self.assertGreater(len(ar_policy), 0)
        self.assertTrue(
            all(c.metadata["knowledge_category"] == "business_policy" for c in en_policy)
        )
        self.assertTrue(
            all(c.metadata["knowledge_category"] == "business_policy" for c in ar_policy)
        )
        self.assertTrue(all(c.metadata["language"] == "en" for c in en_policy))
        self.assertTrue(
            all(c.metadata["language"] in {"ar", "mixed"} for c in ar_policy)
        )

    def test_vector_normalization_and_validation(self) -> None:
        raw = np.array([[3.0, 4.0], [0.0, 5.0]], dtype=np.float32)
        normed = l2_normalize_vectors(raw, expected_dimension=2)
        self.assertEqual(normed.dtype, np.float32)
        np.testing.assert_allclose(np.linalg.norm(normed, axis=1), [1.0, 1.0], atol=1e-5)

        with self.assertRaises(EmbeddingValidationError):
            l2_normalize_vectors(np.array([[0.0, 0.0]], dtype=np.float32))
        with self.assertRaises(EmbeddingValidationError):
            l2_normalize_vectors(np.array([[np.nan, 1.0]], dtype=np.float32))
        with self.assertRaises(EmbeddingValidationError):
            l2_normalize_vectors(raw, expected_dimension=4)

    def test_gemini_provider_requires_key_and_supports_batching_and_retries(self) -> None:
        no_key_settings = RagSettings(GEMINI_API_KEY="")
        provider_no_key = GeminiEmbeddingProvider(settings=no_key_settings)
        with self.assertRaises(EmbeddingConfigurationError):
            provider_no_key.embed_query("What is the transfer fee?")

        fake_models = _FakeGeminiModels(dim=8, fail_first_n=1)
        fake_client = SimpleNamespace(models=fake_models)
        settings = RagSettings(
            GEMINI_API_KEY="dummy-key-for-mock-test",
            GEMINI_EMBEDDING_MODEL="gemini-embedding-2",
            EMBEDDING_BATCH_SIZE=2,
            EMBEDDING_MAX_RETRIES=2,
            EMBEDDING_RETRY_BASE_DELAY=0.0,
        )
        provider = GeminiEmbeddingProvider(settings=settings, client=fake_client)
        vecs = provider.embed_documents(["doc one", "doc two", "doc three"])
        self.assertEqual(vecs.shape, (3, 8))
        np.testing.assert_allclose(np.linalg.norm(vecs, axis=1), [1.0, 1.0, 1.0], atol=1e-5)
        # 1 failed retry + 2 batches = 3 calls
        self.assertEqual(len(fake_models.calls), 3)
        self.assertEqual(fake_models.calls[0]["model"], "gemini-embedding-2")

        q_vec = provider.embed_query("كم رسوم التحويل؟")
        self.assertEqual(q_vec.shape, (8,))
        self.assertAlmostEqual(float(np.linalg.norm(q_vec)), 1.0, places=5)

        # Exhausted retries raises EmbeddingAPIError
        always_fail = SimpleNamespace(models=_FakeGeminiModels(dim=8, fail_first_n=5))
        failing_provider = GeminiEmbeddingProvider(settings=settings, client=always_fail)
        with self.assertRaises(EmbeddingAPIError):
            failing_provider.embed_query("test")

    def test_faiss_persistence_bilingual_retrieval_and_idempotency(self) -> None:
        chunks = load_payflow_kb_chunks(include_internal_spec=False)
        provider = MockEmbeddingProvider(dimension=64)

        with tempfile.TemporaryDirectory() as tmpdir:
            store = FaissVectorStore(tmpdir)
            first = store.add_chunks(chunks, provider)
            self.assertEqual(first.added, len(chunks))
            self.assertEqual(first.skipped_duplicates, 0)
            self.assertEqual(first.total_indexed, len(chunks))

            # Verify all 4 persistence files exist
            for fname in (
                "index.faiss",
                "chunks.jsonl",
                "id_mapping.json",
                "index_meta.json",
            ):
                self.assertTrue((Path(tmpdir) / fname).is_file())

            # Repeated ingestion must not duplicate chunks
            second = store.add_chunks(chunks, provider)
            self.assertEqual(second.added, 0)
            self.assertEqual(second.skipped_duplicates, len(chunks))
            self.assertEqual(second.total_indexed, len(chunks))

            # English retrieval
            en_results = store.search(
                "Internal wallet transfer $0.50 fee",
                provider,
                top_k=3,
            )
            self.assertEqual(len(en_results), 3)
            self.assertTrue(
                any("POL-FEES-2" in r.text for r in en_results),
                f"Expected POL-FEES-2 in {[r.chunk_id for r in en_results]}",
            )

            # Arabic retrieval
            ar_results = store.search(
                "التحويل الداخلي بين المحافظ 0.50 دولار رسوم",
                provider,
                top_k=3,
            )
            self.assertEqual(len(ar_results), 3)
            self.assertTrue(
                any("POL-FEES-2" in r.text for r in ar_results),
                f"Expected Arabic POL-FEES-2 in {[r.chunk_id for r in ar_results]}",
            )

            # Reload from disk into a fresh FaissVectorStore and verify identical results
            reloaded = FaissVectorStore(tmpdir)
            reloaded.load()
            en_reloaded = reloaded.search(
                "Internal wallet transfer $0.50 fee",
                provider,
                top_k=3,
            )
            self.assertEqual(
                [r.chunk_id for r in en_results],
                [r.chunk_id for r in en_reloaded],
            )
            self.assertEqual(en_results[0].text, en_reloaded[0].text)
            self.assertEqual(en_results[0].metadata, en_reloaded[0].metadata)

    def test_incompatible_model_or_corrupted_mapping_fails_safely(self) -> None:
        chunks = load_payflow_kb_chunks(include_internal_spec=False)[:5]
        provider_64 = MockEmbeddingProvider(dimension=64, model_id="mock-v1")
        provider_32 = MockEmbeddingProvider(dimension=32, model_id="mock-v2")

        with tempfile.TemporaryDirectory() as tmpdir:
            store = FaissVectorStore(tmpdir)
            store.add_chunks(chunks, provider_64)

            # Incompatible model/dimension requires explicit rebuild
            with self.assertRaises(IncompatibleIndexError):
                store.search("wallet transfer", provider_32, top_k=2)

            rebuilt = store.rebuild(chunks, provider_32)
            self.assertEqual(rebuilt.added, len(chunks))
            self.assertEqual(store.meta["dimensions"], 32)
            self.assertEqual(store.meta["model_id"], "mock-v2")

            # Corrupt id_mapping.json and verify safe failure
            mapping_path = Path(tmpdir) / "id_mapping.json"
            bad_mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
            bad_mapping["0"] = "non-existent-chunk-id"
            mapping_path.write_text(json.dumps(bad_mapping), encoding="utf-8")

            corrupted_store = FaissVectorStore(tmpdir)
            with self.assertRaises(VectorStoreCorruptionError):
                corrupted_store.load()
