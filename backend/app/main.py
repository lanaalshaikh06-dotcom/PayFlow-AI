from __future__ import annotations

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_rag_settings

from app.rag.embeddings import EmbeddingConfigurationError, EmbeddingError
from app.rag.llm import (
    LLMAPIError,
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMRateLimitError,
    LLMTimeoutError,
)
from app.rag.pipeline import PayFlowRagPipeline, build_default_rag_pipeline
from app.rag.retriever import RetrievalError
from app.rag.vector_store import IncompatibleIndexError, VectorStoreCorruptionError
from app.schemas.rag import (
    CitationSchema,
    HealthResponse,
    RagQueryRequest,
    RagQueryResponse,
)


def create_app(pipeline: PayFlowRagPipeline | None = None) -> FastAPI:
    """Create the minimal PayFlow AI RAG FastAPI application."""
    app = FastAPI(
        title="PayFlow AI RAG API",
        version="0.1.0",
        description="Bilingual customer-facing policy RAG service (Gemini Embedding 2 + FAISS + ALLaM-2-7B).",
    )
    cors_origins = get_rag_settings().get_cors_origins()
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["Content-Type", "Accept"],
        )
    app.state.rag_pipeline = pipeline

    def get_pipeline() -> PayFlowRagPipeline:
        if app.state.rag_pipeline is None:
            app.state.rag_pipeline = build_default_rag_pipeline()
        return app.state.rag_pipeline

    @app.get("/health", response_model=HealthResponse, tags=["system"])
    def health_check(
        active_pipeline: PayFlowRagPipeline = Depends(get_pipeline),
    ) -> HealthResponse:
        store = active_pipeline.retriever.vector_store
        index_available = False
        indexed_chunks = 0
        if store.index is not None:
            index_available = True
            indexed_chunks = int(store.index.ntotal)
        elif store.exists():
            try:
                store.load()
                index_available = store.index is not None
                indexed_chunks = int(store.index.ntotal) if store.index is not None else 0
            except VectorStoreCorruptionError:
                index_available = False
                indexed_chunks = 0

        return HealthResponse(
            status="ok",
            index_available=index_available,
            indexed_chunks=indexed_chunks,
            embedding_model=active_pipeline.retriever.embedding_provider.model_id,
            llm_provider=active_pipeline.generator.llm_provider.provider_name,
            llm_model=active_pipeline.generator.llm_provider.model_id,
        )

    @app.post("/api/v1/rag/ask", response_model=RagQueryResponse, tags=["rag"])
    def ask_policy_question(
        payload: RagQueryRequest,
        active_pipeline: PayFlowRagPipeline = Depends(get_pipeline),
    ) -> RagQueryResponse:
        try:
            result = active_pipeline.ask(
                question=payload.question,
                top_k=payload.top_k,
                language=payload.language,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc
        except (EmbeddingConfigurationError, LLMConfigurationError) as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"RAG service is not configured: {type(exc).__name__}",
            ) from exc
        except (IncompatibleIndexError, VectorStoreCorruptionError) as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Policy index is unavailable or incompatible: {type(exc).__name__}",
            ) from exc
        except LLMRateLimitError as exc:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="LLM provider rate limit exceeded. Please retry later.",
            ) from exc
        except LLMTimeoutError as exc:
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="LLM provider timed out. Please retry later.",
            ) from exc
        except (LLMAuthenticationError, LLMAPIError, EmbeddingError, RetrievalError) as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Upstream RAG provider error: {type(exc).__name__}",
            ) from exc

        return RagQueryResponse(
            answer=result.answer,
            status=result.status,
            language=result.language,
            citations=[CitationSchema(**c.to_dict()) for c in result.citations],
            retrieved_chunk_ids=list(result.retrieved_chunk_ids),
            model=result.model,
            provider=result.provider,
        )

    return app


app = create_app()
