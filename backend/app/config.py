from __future__ import annotations

from pathlib import Path
from typing import Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
DEFAULT_ENV_FILE = BACKEND_DIR / ".env"


class RagSettings(BaseSettings):
    """Configuration for PayFlow AI RAG embeddings and persistent FAISS storage."""

    model_config = SettingsConfigDict(
        env_file=str(DEFAULT_ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: Optional[str] = Field(default=None, alias="GEMINI_API_KEY")
    embedding_provider: str = Field(default="gemini", alias="EMBEDDING_PROVIDER")
    gemini_embedding_model: str = Field(
        default="gemini-embedding-2", alias="GEMINI_EMBEDDING_MODEL"
    )
    embedding_query_task: str = Field(
        default="search result", alias="GEMINI_EMBEDDING_QUERY_TASK"
    )
    embedding_batch_size: int = Field(default=32, alias="EMBEDDING_BATCH_SIZE", ge=1)
    embedding_timeout_seconds: float = Field(
        default=30.0, alias="EMBEDDING_TIMEOUT_SECONDS", gt=0.0
    )
    embedding_max_retries: int = Field(default=3, alias="EMBEDDING_MAX_RETRIES", ge=0)
    embedding_retry_base_delay: float = Field(
        default=1.0, alias="EMBEDDING_RETRY_BASE_DELAY", ge=0.0
    )
    embedding_dimension: Optional[int] = Field(
        default=None, alias="EMBEDDING_DIMENSION", gt=0
    )

    # LLM generation configuration (ALLaM-2-7B via Groq chat-completions)
    groq_api_key: Optional[str] = Field(default=None, alias="GROQ_API_KEY")
    llm_provider: str = Field(default="groq", alias="LLM_PROVIDER")
    groq_model: str = Field(default="allam-2-7b", alias="GROQ_MODEL")
    groq_base_url: str = Field(
        default="https://api.groq.com/openai/v1", alias="GROQ_BASE_URL"
    )
    llm_timeout_seconds: float = Field(
        default=30.0, alias="LLM_TIMEOUT_SECONDS", gt=0.0
    )
    llm_max_retries: int = Field(default=2, alias="LLM_MAX_RETRIES", ge=0)
    llm_retry_base_delay: float = Field(
        default=1.0, alias="LLM_RETRY_BASE_DELAY", ge=0.0
    )
    llm_max_output_tokens: int = Field(
        default=512, alias="LLM_MAX_OUTPUT_TOKENS", ge=1, le=4096
    )
    llm_temperature: float = Field(
        default=0.1, alias="LLM_TEMPERATURE", ge=0.0, le=2.0
    )

    # Retrieval and ALLaM context-window budget settings
    rag_top_k: int = Field(default=5, alias="RAG_TOP_K", ge=1, le=20)
    rag_min_similarity_score: float = Field(
        default=0.35, alias="RAG_MIN_SIMILARITY_SCORE", ge=-1.0, le=1.0
    )
    rag_max_context_tokens: int = Field(
        default=2400, alias="RAG_MAX_CONTEXT_TOKENS", ge=256, le=3500
    )
    rag_max_context_chars: int = Field(
        default=6000, alias="RAG_MAX_CONTEXT_CHARS", ge=200
    )

    # Comma-separated browser origins allowed to access the FastAPI backend
    cors_allowed_origins: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173",
        alias="CORS_ALLOWED_ORIGINS",
    )

    def get_cors_origins(self) -> list[str]:
        return [
            origin.strip()
            for origin in self.cors_allowed_origins.split(",")
            if origin.strip()
        ]

    @field_validator("embedding_dimension", mode="before")
    @classmethod
    def _parse_optional_embedding_dimension(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, bool):
            raise ValueError("EMBEDDING_DIMENSION must be a positive integer.")
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return None
            return stripped
        return value

    kb_dir: Path = BACKEND_DIR / "kb"
    docs_spec_path: Path = REPO_ROOT / "docs" / "business_specification.md"
    indexes_dir: Path = BACKEND_DIR / "indexes"


def get_rag_settings() -> RagSettings:
    """Load RAG settings from backend/.env and environment variables."""
    return RagSettings()
