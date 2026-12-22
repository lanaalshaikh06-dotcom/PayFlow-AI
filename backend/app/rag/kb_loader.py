from __future__ import annotations

from typing import Sequence

from app.config import RagSettings, get_rag_settings
from app.rag.chunker import chunk_document
from app.rag.loader import classify_knowledge_category, load_markdown_document
from app.rag.models import DocumentChunk

APPROVED_CUSTOMER_POLICY_FILENAMES: tuple[str, ...] = (
    "policies_en.md",
    "policies_ar.md",
)


def load_payflow_kb_chunks(
    settings: RagSettings | None = None,
    include_internal_spec: bool = False,
    approved_policy_filenames: Sequence[str] = APPROVED_CUSTOMER_POLICY_FILENAMES,
    max_chars: int = 1200,
) -> list[DocumentChunk]:
    """Load explicitly approved customer-facing policy docs; internal spec is strictly opt-in."""
    cfg = settings or get_rag_settings()
    repo_root = cfg.docs_spec_path.parent.parent
    chunks: list[DocumentChunk] = []

    if cfg.kb_dir.is_dir():
        for filename in approved_policy_filenames:
            md_file = cfg.kb_dir / filename
            if not md_file.is_file():
                continue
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
