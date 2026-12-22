from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from google.genai import _transformers, types
from google.genai.models import _EmbedContentParametersPrivate_to_mldev

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import RagSettings, get_rag_settings  # noqa: E402
from app.rag import (  # noqa: E402
    DEFAULT_GEMINI_QUERY_TASK,
    GEMINI_FORMAT_MODE,
    EmbeddingAPIError,
    EmbeddingConfigurationError,
    EmbeddingValidationError,
    FaissVectorStore,
    GeminiEmbeddingProvider,
    IncompatibleIndexError,
    MockEmbeddingProvider,
    VectorStoreCorruptionError,
    format_document_for_gemini,
    format_query_for_gemini,
    l2_normalize_vectors,
    load_payflow_kb_chunks,
)


class _DummyMLDevApiClient:
    vertexai = False


class _RealisticGeminiModels:
    """Mimics google-genai MLDev embed_content request normalization for Gemini Embedding 2."""

    def __init__(
        self,
        dim: int = 8,
        fail_first_n: int = 0,
        fail_status_code: int | None = None,
        override_embeddings: object | None = None,
    ) -> None:
        self.dim = dim
        self.fail_first_n = fail_first_n
        self.fail_status_code = fail_status_code
        self.override_embeddings = override_embeddings
        self.calls: list[dict[str, object]] = []

    def embed_content(
        self,
        *,
        model: str,
        contents: object,
        config: object = None,
    ) -> object:
        # Run the actual installed SDK normalizer and MLDev payload builder
        if _transformers.t_is_multimodal_embedding_model(model):
            normalized_contents = _transformers.t_contents(contents)
        else:
            normalized_contents = contents

        pm = types._EmbedContentParametersPrivate(
            model=model,
            contents=normalized_contents,
            config=config,
        )
        mldev_payload = _EmbedContentParametersPrivate_to_mldev(
            _DummyMLDevApiClient(), pm, None, pm
        )
        requests = mldev_payload.get("requests", [])

        self.calls.append(
            {
                "model": model,
                "raw_contents": contents,
                "normalized_contents": normalized_contents,
                "config": config,
                "mldev_payload": mldev_payload,
                "request_count": len(requests),
            }
        )

        if self.fail_first_n > 0:
            self.fail_first_n -= 1
            exc = RuntimeError("simulated api failure")
            if self.fail_status_code is not None:
                setattr(exc, "status_code", self.fail_status_code)
            raise exc

        if self.override_embeddings is not None:
            return SimpleNamespace(embeddings=self.override_embeddings)

        # Return exactly one vector per MLDev request entry (mirrors Gemini Embedding 2)
        embeddings = []
        for idx, req in enumerate(requests):
            content_obj = req.get("content")
            parts_text = " ".join(
                p.text for p in getattr(content_obj, "parts", []) if getattr(p, "text", None)
            )
            seed = sum(ord(ch) for ch in parts_text) + idx
            vec = [float(((seed + i * 17) % 13) + 1) for i in range(self.dim)]
            embeddings.append(SimpleNamespace(values=vec))
        return SimpleNamespace(embeddings=embeddings)


def _live_gemini_tests_enabled() -> bool:
    if os.getenv("RUN_LIVE_GEMINI_TESTS") != "1":
        return False
    return bool((get_rag_settings().gemini_api_key or "").strip())


class TestRagEmbeddingsAndFaiss(unittest.TestCase):
    def test_bilingual_kb_loads_en_ar_and_separates_policies(self) -> None:
        chunks = load_payflow_kb_chunks()
        sources = {c.metadata["source_filename"] for c in chunks}
        self.assertEqual(sources, {"policies_en.md", "policies_ar.md"})
        en_policy = [
            c for c in chunks if c.metadata["source_filename"] == "policies_en.md"
        ]
        ar_policy = [
            c for c in chunks if c.metadata["source_filename"] == "policies_ar.md"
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
        self.assertTrue(all(c.metadata["language"] == "ar" for c in ar_policy))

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
            l2_normalize_vectors(np.array([[np.inf, 1.0]], dtype=np.float32))
        with self.assertRaises(EmbeddingValidationError):
            l2_normalize_vectors(np.array([[True, False]]))
        with self.assertRaises(EmbeddingValidationError):
            l2_normalize_vectors(raw, expected_dimension=4)

    def test_gemini_prompt_formatting_avoids_duplicate_prefixes(self) -> None:
        doc_no_title = format_document_for_gemini("Internal transfer fee is $0.50.")
        self.assertEqual(doc_no_title, "title: none | text: Internal transfer fee is $0.50.")

        doc_with_title = format_document_for_gemini(
            "Internal transfer fee is $0.50.",
            title="Transaction\n  Fees",
        )
        self.assertEqual(
            doc_with_title, "title: Transaction Fees | text: Internal transfer fee is $0.50."
        )
        # Re-formatting must not duplicate prefix
        self.assertEqual(
            format_document_for_gemini(doc_with_title, title="Other Title"),
            doc_with_title,
        )

        ar_query = format_query_for_gemini("كم رسوم التحويل؟")
        self.assertEqual(
            ar_query, f"task: {DEFAULT_GEMINI_QUERY_TASK} | query: كم رسوم التحويل؟"
        )
        self.assertEqual(format_query_for_gemini(ar_query), ar_query)

        custom_query = format_query_for_gemini(
            "What is the fee?", task="question answering"
        )
        self.assertEqual(
            custom_query, "task: question answering | query: What is the fee?"
        )
        self.assertEqual(
            format_query_for_gemini(custom_query, task="search result"),
            custom_query,
        )

        with self.assertRaises(EmbeddingValidationError):
            format_document_for_gemini("   ")
        with self.assertRaises(EmbeddingValidationError):
            format_query_for_gemini("   ")

    def test_gemini_sends_independent_contents_and_never_sends_task_type(self) -> None:
        fake_models = _RealisticGeminiModels(dim=8, fail_first_n=1)
        fake_client = SimpleNamespace(models=fake_models)
        settings = RagSettings(
            GEMINI_API_KEY="dummy-key-for-mock-test",
            GEMINI_EMBEDDING_MODEL="gemini-embedding-2",
            GEMINI_EMBEDDING_QUERY_TASK="search result",
            EMBEDDING_BATCH_SIZE=2,
            EMBEDDING_MAX_RETRIES=2,
            EMBEDDING_RETRY_BASE_DELAY=0.0,
            EMBEDDING_DIMENSION=8,
        )
        provider = GeminiEmbeddingProvider(settings=settings, client=fake_client)

        vecs = provider.embed_documents(
            ["doc one", "رسوم التحويل الداخلي", "doc three"],
            titles=["Doc 1", "الرسوم", None],
        )
        self.assertEqual(vecs.shape, (3, 8))
        np.testing.assert_allclose(np.linalg.norm(vecs, axis=1), [1.0, 1.0, 1.0], atol=1e-5)

        # 1 transient failure + 2 batches (size 2, then size 1) = 3 calls
        self.assertEqual(len(fake_models.calls), 3)

        first_call = fake_models.calls[0]
        self.assertEqual(first_call["model"], "gemini-embedding-2")
        self.assertEqual(first_call["request_count"], 2)
        raw_contents = first_call["raw_contents"]
        self.assertIsInstance(raw_contents, list)
        self.assertEqual(len(raw_contents), 2)
        for item in raw_contents:
            self.assertIsInstance(item, types.Content)
            self.assertEqual(len(item.parts), 1)
            self.assertIsInstance(item.parts[0].text, str)

        self.assertEqual(
            raw_contents[0].parts[0].text, "title: Doc 1 | text: doc one"
        )
        self.assertEqual(
            raw_contents[1].parts[0].text, "title: الرسوم | text: رسوم التحويل الداخلي"
        )
        # Verify MLDev payload never contains taskType or title
        for call in fake_models.calls:
            cfg = call["config"]
            if cfg is not None:
                self.assertIsNone(getattr(cfg, "task_type", None))
                self.assertIsNone(getattr(cfg, "title", None))
            for req in call["mldev_payload"]["requests"]:
                self.assertNotIn("taskType", req)
                self.assertNotIn("title", req)
                self.assertEqual(req["outputDimensionality"], 8)

        # Third document has no title -> title: none
        third_call = fake_models.calls[2]
        self.assertEqual(third_call["request_count"], 1)
        self.assertEqual(
            third_call["raw_contents"][0].parts[0].text,
            "title: none | text: doc three",
        )

        # Query call with Arabic text and no dimension configured (config should be None)
        no_dim_models = _RealisticGeminiModels(dim=8)
        no_dim_settings = RagSettings(
            GEMINI_API_KEY="dummy-key-for-mock-test",
            GEMINI_EMBEDDING_MODEL="gemini-embedding-2",
            EMBEDDING_DIMENSION=None,
        )
        no_dim_provider = GeminiEmbeddingProvider(
            settings=no_dim_settings,
            client=SimpleNamespace(models=no_dim_models),
        )
        q_vec = no_dim_provider.embed_query("كم رسوم التحويل؟")
        self.assertEqual(q_vec.shape, (8,))
        self.assertAlmostEqual(float(np.linalg.norm(q_vec)), 1.0, places=5)
        self.assertIsNone(no_dim_models.calls[0]["config"])
        self.assertEqual(no_dim_models.calls[0]["request_count"], 1)
        self.assertEqual(
            no_dim_models.calls[0]["raw_contents"][0].parts[0].text,
            "task: search result | query: كم رسوم التحويل؟",
        )

    def test_gemini_requires_key_and_handles_validation_and_api_errors(self) -> None:
        no_key_settings = RagSettings(GEMINI_API_KEY="")
        provider_no_key = GeminiEmbeddingProvider(settings=no_key_settings)
        with self.assertRaises(EmbeddingConfigurationError):
            provider_no_key.embed_query("What is the transfer fee?")

        base_settings = RagSettings(
            GEMINI_API_KEY="dummy-key-for-mock-test",
            GEMINI_EMBEDDING_MODEL="gemini-embedding-2",
            EMBEDDING_MAX_RETRIES=2,
            EMBEDDING_RETRY_BASE_DELAY=0.0,
        )

        # Titles length mismatch
        provider_ok = GeminiEmbeddingProvider(
            settings=base_settings,
            client=SimpleNamespace(models=_RealisticGeminiModels(dim=4)),
        )
        with self.assertRaises(EmbeddingValidationError):
            provider_ok.embed_documents(["a", "b"], titles=["only-one"])

        # Count mismatch (e.g. API returns 1 aggregated embedding for 2 inputs) fails immediately without retry
        count_mismatch_models = _RealisticGeminiModels(
            dim=4,
            override_embeddings=[SimpleNamespace(values=[1.0, 2.0, 3.0, 4.0])],
        )
        mismatch_provider = GeminiEmbeddingProvider(
            settings=base_settings,
            client=SimpleNamespace(models=count_mismatch_models),
        )
        with self.assertRaises(EmbeddingValidationError):
            mismatch_provider.embed_documents(["doc one", "doc two"])
        self.assertEqual(len(count_mismatch_models.calls), 1)

        # Invalid vectors: NaN, bool, ragged dimensions, empty values, missing values
        invalid_cases = [
            [SimpleNamespace(values=[float("nan"), 1.0, 2.0, 3.0])],
            [SimpleNamespace(values=[float("inf"), 1.0, 2.0, 3.0])],
            [SimpleNamespace(values=[True, 1.0, 2.0, 3.0])],
            [SimpleNamespace(values=["bad", 1.0, 2.0, 3.0])],
            [SimpleNamespace(values=[])],
            [SimpleNamespace()],
        ]
        for bad_embeddings in invalid_cases:
            bad_models = _RealisticGeminiModels(dim=4, override_embeddings=bad_embeddings)
            bad_provider = GeminiEmbeddingProvider(
                settings=base_settings,
                client=SimpleNamespace(models=bad_models),
            )
            with self.assertRaises(EmbeddingValidationError):
                bad_provider.embed_query("test")
            self.assertEqual(len(bad_models.calls), 1)

        ragged_models = _RealisticGeminiModels(
            dim=4,
            override_embeddings=[
                SimpleNamespace(values=[1.0, 2.0, 3.0, 4.0]),
                SimpleNamespace(values=[1.0, 2.0]),
            ],
        )
        ragged_provider = GeminiEmbeddingProvider(
            settings=base_settings,
            client=SimpleNamespace(models=ragged_models),
        )
        with self.assertRaises(EmbeddingValidationError):
            ragged_provider.embed_documents(["one", "two"])

        # Non-retryable 400 error fails on first attempt
        bad_req_models = _RealisticGeminiModels(
            dim=4, fail_first_n=5, fail_status_code=400
        )
        bad_req_provider = GeminiEmbeddingProvider(
            settings=base_settings,
            client=SimpleNamespace(models=bad_req_models),
        )
        with self.assertRaises(EmbeddingAPIError):
            bad_req_provider.embed_query("test")
        self.assertEqual(len(bad_req_models.calls), 1)

        # Transient error exhausted after max_retries + 1 attempts
        always_fail_models = _RealisticGeminiModels(dim=4, fail_first_n=5)
        failing_provider = GeminiEmbeddingProvider(
            settings=base_settings,
            client=SimpleNamespace(models=always_fail_models),
        )
        with self.assertRaises(EmbeddingAPIError):
            failing_provider.embed_query("test")
        self.assertEqual(len(always_fail_models.calls), 3)

    def test_faiss_persistence_bilingual_retrieval_and_idempotency(self) -> None:
        chunks = load_payflow_kb_chunks(include_internal_spec=False)
        provider = MockEmbeddingProvider(dimension=64)

        with tempfile.TemporaryDirectory() as tmpdir:
            store = FaissVectorStore(tmpdir)
            first = store.add_chunks(chunks, provider)
            self.assertEqual(first.added, len(chunks))
            self.assertEqual(first.skipped_duplicates, 0)
            self.assertEqual(first.total_indexed, len(chunks))

            # Verify all 4 persistence files exist and index_meta records embedding_config
            for fname in (
                "index.faiss",
                "chunks.jsonl",
                "id_mapping.json",
                "index_meta.json",
            ):
                self.assertTrue((Path(tmpdir) / fname).is_file())

            meta = json.loads((Path(tmpdir) / "index_meta.json").read_text(encoding="utf-8"))
            self.assertIn("embedding_config", meta)
            self.assertEqual(meta["embedding_config"], provider.get_formatting_config())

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

    def test_incompatible_embedding_formatting_and_corrupted_mapping_fail_safely(self) -> None:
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

        # Verify Gemini formatting config incompatibility (e.g. different query task or missing config)
        with tempfile.TemporaryDirectory() as tmpdir:
            fake_client = SimpleNamespace(models=_RealisticGeminiModels(dim=8))
            settings_search = RagSettings(
                GEMINI_API_KEY="dummy-key-for-mock-test",
                GEMINI_EMBEDDING_MODEL="gemini-embedding-2",
                GEMINI_EMBEDDING_QUERY_TASK="search result",
                EMBEDDING_DIMENSION=8,
            )
            settings_qa = RagSettings(
                GEMINI_API_KEY="dummy-key-for-mock-test",
                GEMINI_EMBEDDING_MODEL="gemini-embedding-2",
                GEMINI_EMBEDDING_QUERY_TASK="question answering",
                EMBEDDING_DIMENSION=8,
            )
            gemini_search = GeminiEmbeddingProvider(settings=settings_search, client=fake_client)
            gemini_qa = GeminiEmbeddingProvider(settings=settings_qa, client=fake_client)

            store = FaissVectorStore(tmpdir)
            store.add_chunks(chunks[:3], gemini_search)
            self.assertEqual(
                store.meta["embedding_config"]["format_mode"], GEMINI_FORMAT_MODE
            )
            self.assertEqual(
                store.meta["embedding_config"]["query_task"], "search result"
            )
            # Verify vector store passed section_title to Gemini formatter
            first_doc_text = fake_client.models.calls[0]["raw_contents"][0].parts[0].text
            expected_title = " ".join(chunks[0].metadata["section_title"].split())
            self.assertTrue(
                first_doc_text.startswith(f"title: {expected_title} | text: ")
            )

            with self.assertRaises(IncompatibleIndexError):
                store.search("wallet fee", gemini_qa, top_k=2)

            # Missing embedding_config (legacy index) must also require rebuild
            meta_path = Path(tmpdir) / "index_meta.json"
            legacy_meta = json.loads(meta_path.read_text(encoding="utf-8"))
            legacy_meta.pop("embedding_config", None)
            meta_path.write_text(json.dumps(legacy_meta), encoding="utf-8")

            reloaded_legacy = FaissVectorStore(tmpdir)
            reloaded_legacy.load()
            with self.assertRaises(IncompatibleIndexError):
                reloaded_legacy.search("wallet fee", gemini_search, top_k=2)

    @unittest.skipUnless(
        _live_gemini_tests_enabled(),
        "Opt-in live Gemini test skipped (set RUN_LIVE_GEMINI_TESTS=1 and configure GEMINI_API_KEY).",
    )
    def test_live_gemini_embedding_2_bilingual_integration(self) -> None:
        settings = get_rag_settings()
        provider = GeminiEmbeddingProvider(settings=settings)
        docs = [
            "Internal wallet transfer fee is $0.50.",
            "رسوم التحويل الداخلي بين المحافظ هي 0.50 دولار.",
        ]
        doc_vecs = provider.embed_documents(docs, titles=["Fees", "الرسوم"])
        self.assertEqual(doc_vecs.shape[0], 2)
        self.assertTrue(np.all(np.isfinite(doc_vecs)))
        np.testing.assert_allclose(np.linalg.norm(doc_vecs, axis=1), [1.0, 1.0], atol=1e-4)

        q_en = provider.embed_query("What is the internal wallet transfer fee?")
        q_ar = provider.embed_query("كم رسوم التحويل الداخلي؟")
        self.assertEqual(q_en.shape, (doc_vecs.shape[1],))
        self.assertEqual(q_ar.shape, (doc_vecs.shape[1],))
        self.assertAlmostEqual(float(np.linalg.norm(q_en)), 1.0, places=4)
        self.assertAlmostEqual(float(np.linalg.norm(q_ar)), 1.0, places=4)
