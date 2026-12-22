from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.config import RagSettings, get_rag_settings
from app.rag.embeddings import BaseEmbeddingProvider, GeminiEmbeddingProvider
from app.rag.generator import (
    AnswerStatus,
    CustomerLanguage,
    GroundedAnswerGenerator,
    detect_customer_language,
    get_abstention_message,
)
from app.rag.llm import BaseLLMProvider, GroqLLMProvider
from app.rag.retriever import PolicyRetrievalService, RetrievedChunk
from app.rag.vector_store import FaissVectorStore


@dataclass(frozen=True)
class Citation:
    """Source citation metadata attached to a grounded RAG response."""

    document_id: str
    document_title: str
    version: str | None
    section_id: str
    section_title: str
    language: str
    chunk_id: str
    score: float
    source_filename: str
    source_path: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "document_id": self.document_id,
            "document_title": self.document_title,
            "version": self.version,
            "section_id": self.section_id,
            "section_title": self.section_title,
            "language": self.language,
            "chunk_id": self.chunk_id,
            "score": self.score,
            "source_filename": self.source_filename,
            "source_path": self.source_path,
        }


@dataclass(frozen=True)
class RagResponse:
    """Structured response produced by PayFlowRagPipeline."""

    answer: str
    status: AnswerStatus
    language: CustomerLanguage
    citations: tuple[Citation, ...]
    retrieved_chunk_ids: tuple[str, ...]
    model: str
    provider: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "answer": self.answer,
            "status": self.status,
            "language": self.language,
            "citations": [c.to_dict() for c in self.citations],
            "retrieved_chunk_ids": list(self.retrieved_chunk_ids),
            "model": self.model,
            "provider": self.provider,
        }


def _chunk_to_citation(chunk: RetrievedChunk) -> Citation:
    return Citation(
        document_id=chunk.document_id,
        document_title=chunk.document_title,
        version=chunk.version,
        section_id=chunk.section_id,
        section_title=chunk.section_title,
        language=chunk.language,
        chunk_id=chunk.chunk_id,
        score=round(float(chunk.score), 6),
        source_filename=chunk.source_filename,
        source_path=chunk.source_path,
    )


class PayFlowRagPipeline:
    """Unified RAG pipeline: Question -> Embed -> FAISS -> Security -> ALLaM -> Answer + Citations."""

    def __init__(
        self,
        retriever: PolicyRetrievalService,
        generator: GroundedAnswerGenerator,
    ) -> None:
        self.retriever = retriever
        self.generator = generator

    def ask(
        self,
        question: str,
        *,
        top_k: int | None = None,
        min_similarity_score: float | None = None,
        language: CustomerLanguage | None = None,
    ) -> RagResponse:
        if not isinstance(question, str) or not question.strip():
            raise ValueError("Question must be a non-empty string.")

        resolved_language = detect_customer_language(
            question,
            preferred_language=language,
        )
        outcome = self.retriever.retrieve(
            query=question.strip(),
            top_k=top_k,
            min_similarity_score=min_similarity_score,
        )
        retrieved_ids = tuple(chunk.chunk_id for chunk in outcome.chunks)

        if outcome.status != "ok":
            reason = (
                outcome.status
                if outcome.status in ("conflicting_versions", "empty_index")
                else "default"
            )
            return RagResponse(
                answer=get_abstention_message(resolved_language, reason=reason),
                status="insufficient_evidence",
                language=resolved_language,
                citations=(),
                retrieved_chunk_ids=retrieved_ids,
                model=self.generator.llm_provider.model_id,
                provider=self.generator.llm_provider.provider_name,
            )

        generated = self.generator.generate_answer(
            question=question.strip(),
            language=resolved_language,
            chunks=outcome.chunks,
        )
        citations = tuple(_chunk_to_citation(chunk) for chunk in generated.cited_chunks)
        return RagResponse(
            answer=generated.answer,
            status=generated.status,
            language=generated.language,
            citations=citations,
            retrieved_chunk_ids=retrieved_ids,
            model=generated.model,
            provider=generated.provider,
        )


def build_default_rag_pipeline(
    settings: RagSettings | None = None,
    *,
    embedding_provider: BaseEmbeddingProvider | None = None,
    vector_store: FaissVectorStore | None = None,
    llm_provider: BaseLLMProvider | None = None,
) -> PayFlowRagPipeline:
    """Construct the default PayFlow AI RAG pipeline (Gemini Embedding 2 + FAISS + ALLaM via Groq)."""
    cfg = settings or get_rag_settings()
    emb = embedding_provider or GeminiEmbeddingProvider(settings=cfg)
    store = vector_store or FaissVectorStore(cfg.indexes_dir)
    llm = llm_provider or GroqLLMProvider(settings=cfg)

    retriever = PolicyRetrievalService(
        vector_store=store,
        embedding_provider=emb,
        default_top_k=cfg.rag_top_k,
        min_similarity_score=cfg.rag_min_similarity_score,
    )
    generator = GroundedAnswerGenerator(
        llm_provider=llm,
        max_context_tokens=cfg.rag_max_context_tokens,
        max_context_chars=cfg.rag_max_context_chars,
        max_output_tokens=cfg.llm_max_output_tokens,
        temperature=cfg.llm_temperature,
    )
    return PayFlowRagPipeline(retriever=retriever, generator=generator)
