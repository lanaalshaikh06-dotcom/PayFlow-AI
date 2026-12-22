from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator


class RagQueryRequest(BaseModel):
    """Request payload for customer-facing PayFlow Wallet policy RAG queries."""

    question: str = Field(..., min_length=1, max_length=2000)
    top_k: Optional[int] = Field(default=None, ge=1, le=20)
    language: Optional[Literal["ar", "en"]] = Field(default=None)

    @field_validator("question")
    @classmethod
    def _strip_and_require_question(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Question must not be blank.")
        return stripped


class CitationSchema(BaseModel):
    """Source citation metadata linking an answer to retrieved policy evidence."""

    document_id: str
    document_title: str
    version: Optional[str] = None
    section_id: str
    section_title: str
    language: str
    chunk_id: str
    score: float
    source_filename: str
    source_path: str


class RagQueryResponse(BaseModel):
    """Grounded bilingual RAG answer response."""

    answer: str
    status: Literal["answered", "insufficient_evidence"]
    language: Literal["ar", "en"]
    citations: list[CitationSchema]
    retrieved_chunk_ids: list[str]
    model: str
    provider: str


class HealthResponse(BaseModel):
    """Health and readiness information (never exposes secrets)."""

    status: Literal["ok"]
    index_available: bool
    indexed_chunks: int
    embedding_model: str
    llm_provider: str
    llm_model: str
