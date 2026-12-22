from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Sequence

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_rag_settings  # noqa: E402
from app.rag import (  # noqa: E402
    ALLAM_DEFAULT_MODEL_ID,
    APPROVED_CUSTOMER_POLICY_FILENAMES,
    MOCK_LLM_MODEL_ID,
    ChatMessage,
    DocumentChunk,
    FaissVectorStore,
    GroundedAnswerGenerator,
    MockEmbeddingProvider,
    MockLLMProvider,
    PayFlowRagPipeline,
    PolicyRetrievalService,
    build_default_rag_pipeline,
    load_payflow_kb_chunks,
)


def _offline_mock_handler(
    messages: Sequence[ChatMessage],
    _max_tokens: int | None,
    _temperature: float | None,
) -> str:
    user_prompt = messages[-1].content
    if "قديش" in user_prompt or "كم " in user_prompt or "رسوم" in user_prompt:
        if "0.50" in user_prompt:
            return "رسوم التحويل الداخلي بين المحافظ هي 0.50 دولار، بينما الشحن والدفع للتجار مجانية [E1]."
        return "INSUFFICIENT_EVIDENCE"
    if "0.50" in user_prompt or "$0.50" in user_prompt:
        return "The internal wallet transfer fee is $0.50. Top-ups and online merchant payments are free [E1]."
    return "INSUFFICIENT_EVIDENCE"


def _assert_isolation_against_internal_and_unclassified(
    approved_chunks: Sequence[DocumentChunk],
    embedder: MockEmbeddingProvider,
) -> None:
    """Verify internal spec and unclassified chunks never appear in customer retrieval."""
    internal_probe = DocumentChunk(
        chunk_id="probe_internal_spec",
        text="INTERNAL ONLY: business_specification.md development scope LangGraph notes.",
        raw_text="INTERNAL ONLY: business_specification.md development scope LangGraph notes.",
        metadata={
            "chunk_id": "probe_internal_spec",
            "source_filename": "business_specification.md",
            "source_path": "docs/business_specification.md",
            "doc_title": "Internal Spec",
            "knowledge_category": "internal_implementation",
            "section_number": "12",
            "section_title": "Development Scope",
            "language": "en",
        },
    )
    unclassified_probe = DocumentChunk(
        chunk_id="probe_unclassified",
        text="Internal wallet transfer fee is $0.50 without category classification.",
        raw_text="Internal wallet transfer fee is $0.50 without category classification.",
        metadata={
            "chunk_id": "probe_unclassified",
            "source_filename": "unapproved_draft.md",
            "source_path": "backend/kb/unapproved_draft.md",
            "doc_title": "Draft",
            "section_number": "1",
            "section_title": "Draft Fees",
            "language": "en",
        },
    )

    with tempfile.TemporaryDirectory() as iso_dir:
        iso_store = FaissVectorStore(iso_dir)
        iso_store.sync_chunks(
            list(approved_chunks) + [internal_probe, unclassified_probe],
            embedder,
        )
        customer_retriever = PolicyRetrievalService(
            vector_store=iso_store,
            embedding_provider=embedder,
            default_top_k=5,
            min_similarity_score=0.05,
            allowed_source_filenames=APPROVED_CUSTOMER_POLICY_FILENAMES,
        )
        res = customer_retriever.retrieve("Internal wallet transfer fee business_specification")
        returned_ids = {c.chunk_id for c in res.chunks}
        assert "probe_internal_spec" not in returned_ids, "Internal spec chunk leaked!"
        assert "probe_unclassified" not in returned_ids, "Unclassified chunk leaked!"
        assert all(c.category == "business_policy" for c in res.chunks)
        assert all(
            c.source_filename in APPROVED_CUSTOMER_POLICY_FILENAMES for c in res.chunks
        )
        assert res.filtered_out_security >= 2, "Expected internal/unclassified chunks to be filtered."


def _run_mock_demo() -> int:
    # Customer-facing smoke test loads ONLY explicitly approved business-policy documents
    chunks = load_payflow_kb_chunks(include_internal_spec=False)
    assert chunks, "Expected approved policy chunks to be loaded."
    indexed_sources = {c.metadata.get("source_filename") for c in chunks}
    assert indexed_sources == set(APPROVED_CUSTOMER_POLICY_FILENAMES), (
        f"Unexpected sources in customer smoke test: {indexed_sources}"
    )
    assert "business_specification.md" not in indexed_sources
    assert all(c.metadata.get("knowledge_category") == "business_policy" for c in chunks)

    # Assert all Arabic policy chunks are tagged 'ar', never 'mixed'
    ar_chunks = [c for c in chunks if c.metadata.get("source_filename") == "policies_ar.md"]
    assert ar_chunks, "Expected Arabic policy chunks."
    non_ar = [
        (c.chunk_id, c.metadata.get("language"))
        for c in ar_chunks
        if c.metadata.get("language") != "ar"
    ]
    assert not non_ar, f"Arabic policy chunks misclassified: {non_ar}"

    embedder = MockEmbeddingProvider(dimension=128)
    llm = MockLLMProvider(handler=_offline_mock_handler)
    assert llm.provider_name == "mock"
    assert llm.model_id == MOCK_LLM_MODEL_ID
    assert llm.model_id != ALLAM_DEFAULT_MODEL_ID

    _assert_isolation_against_internal_and_unclassified(chunks, embedder)

    with tempfile.TemporaryDirectory() as tmpdir:
        store = FaissVectorStore(tmpdir)
        store.sync_chunks(chunks, embedder)
        retriever = PolicyRetrievalService(
            vector_store=store,
            embedding_provider=embedder,
            default_top_k=3,
            min_similarity_score=0.1,
            allowed_source_filenames=APPROVED_CUSTOMER_POLICY_FILENAMES,
        )
        pipeline = PayFlowRagPipeline(
            retriever=retriever,
            generator=GroundedAnswerGenerator(llm),
        )

        # 1. English fee question
        q_en = "What is the internal wallet transfer fee?"
        r_en = pipeline.ask(q_en)
        print(f"\nQUESTION: {q_en}")
        print(json.dumps(r_en.to_dict(), ensure_ascii=False, indent=2))
        assert r_en.status == "answered"
        assert r_en.language == "en"
        assert r_en.provider == "mock"
        assert r_en.model == MOCK_LLM_MODEL_ID and r_en.model != ALLAM_DEFAULT_MODEL_ID
        assert any(
            c.section_id == "POL-FEES-2" and c.source_filename == "policies_en.md"
            for c in r_en.citations
        ), f"Expected POL-FEES-2 (policies_en.md) citation, got {r_en.citations}"

        # 2. Arabic MSA fee question
        q_ar = "كم رسوم التحويل الداخلي بين المحافظ؟"
        r_ar = pipeline.ask(q_ar)
        print(f"\nQUESTION: {q_ar}")
        print(json.dumps(r_ar.to_dict(), ensure_ascii=False, indent=2))
        assert r_ar.status == "answered"
        assert r_ar.language == "ar"
        assert r_ar.provider == "mock"
        assert r_ar.model == MOCK_LLM_MODEL_ID and r_ar.model != ALLAM_DEFAULT_MODEL_ID
        assert any(
            c.section_id == "POL-FEES-2"
            and c.source_filename == "policies_ar.md"
            and c.language == "ar"
            for c in r_ar.citations
        ), f"Expected POL-FEES-2 (policies_ar.md, language=ar), got {r_ar.citations}"

        # 3. Syrian Arabic fee question
        q_sy = "قديش بتاخدوا رسوم على التحويل؟"
        r_sy = pipeline.ask(q_sy)
        print(f"\nQUESTION: {q_sy}")
        print(json.dumps(r_sy.to_dict(), ensure_ascii=False, indent=2))
        assert r_sy.language == "ar"
        assert r_sy.provider == "mock"
        assert r_sy.model == MOCK_LLM_MODEL_ID and r_sy.model != ALLAM_DEFAULT_MODEL_ID
        assert r_sy.retrieved_chunk_ids, "Expected Syrian Arabic query to retrieve policy evidence."
        assert any(
            c.source_filename == "policies_ar.md" and c.language == "ar"
            for c in r_sy.citations
        ), f"Expected Arabic policy citation for Syrian query, got {r_sy.citations}"

        # 4. Unsupported out-of-scope question
        q_oos = "Does PayFlow Wallet offer bitcoin mortgages?"
        r_oos = pipeline.ask(q_oos)
        print(f"\nQUESTION: {q_oos}")
        print(json.dumps(r_oos.to_dict(), ensure_ascii=False, indent=2))
        assert r_oos.status == "insufficient_evidence"
        assert r_oos.citations == ()
        assert r_oos.provider == "mock"
        assert r_oos.model == MOCK_LLM_MODEL_ID and r_oos.model != ALLAM_DEFAULT_MODEL_ID

        # Confirm zero internal specification chunks appeared anywhere in retrieved IDs
        for resp in (r_en, r_ar, r_sy, r_oos):
            assert not any("business_specification" in cid for cid in resp.retrieved_chunk_ids)

    print("\nALL SMOKE TEST ASSERTIONS PASSED.")
    return 0


def _run_live_demo(question: str) -> int:
    settings = get_rag_settings()
    if not (settings.gemini_api_key or "").strip():
        print("ERROR: GEMINI_API_KEY is not set in backend/.env or environment.")
        return 1
    if not (settings.groq_api_key or "").strip():
        print("ERROR: GROQ_API_KEY is not set in backend/.env or environment.")
        return 1

    pipeline = build_default_rag_pipeline(settings=settings)
    if not pipeline.retriever.vector_store.exists():
        print(
            f"ERROR: FAISS index not found at {settings.indexes_dir}. "
            "Build it with Gemini Embedding 2 before running --mode live."
        )
        return 1

    resp = pipeline.ask(question)
    print(json.dumps(resp.to_dict(), ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="PayFlow AI bilingual RAG smoke test")
    parser.add_argument(
        "--mode",
        choices=("mock", "live"),
        default="mock",
        help="Use offline mock providers (default) or real Gemini+Groq APIs.",
    )
    parser.add_argument(
        "--question",
        default="What is the internal wallet transfer fee?",
        help="Question to ask in live mode.",
    )
    args = parser.parse_args()
    if args.mode == "mock":
        return _run_mock_demo()
    return _run_live_demo(args.question)


if __name__ == "__main__":
    raise SystemExit(main())
