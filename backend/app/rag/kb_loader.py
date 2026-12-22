from __future__ import annotations

from pathlib import Path

from app.config import RagSettings, get_rag_settings
from app.rag.chunker import chunk_document
from app.rag.loader import classify_knowledge_category, load_markdown_document
from app.rag.models import DocumentChunk


def load_payflow_kb_chunks(
    settings: RagSettings | None = None,
    include_internal_spec: bool = True,
    max_chars: int = 1200,
) -> list[DocumentChunk]:
    """Load and chunk bilingual KB policies and (optionally) docs/business_specification.md."""
    cfg = settings or get_rag_settings()
    repo_root = cfg.docs_spec_path.parent.parent
    chunks: list[DocumentChunk] = []

    if cfg.kb_dir.is_dir():
        for md_file in sorted(cfg.kb_dir.glob("*.md")):
            doc = load_markdown_document(
                file_path=md_file,
                repo_root=repo_root,
                category_classifier=lambda _sec: "business_policy",
            )
            chunks.extend(chunk_document(doc, max_chars=max_chars))

    if include_internal_spec and cfg.docs_spec_path.is_file():
        spec_doc = load_markdown_document(
            file_path=cfg.docs_spec_path,
            repo_root=repo_root,
            category_classifier=classify_knowledge_category,
        )
        chunks.extend(chunk_document(spec_doc, max_chars=max_chars))

    return chunks
