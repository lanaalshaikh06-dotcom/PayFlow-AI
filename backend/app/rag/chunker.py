from __future__ import annotations

import hashlib
import re
from pathlib import Path

from app.rag.cleaner import detect_language
from app.rag.loader import _contains_markdown_table, load_markdown_document
from app.rag.models import DocumentChunk, MarkdownSection, ParsedMarkdownDocument

_LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+")
_TABLE_LINE_RE = re.compile(r"^\s*\|.*\|\s*$")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?؟])\s+")


def _split_into_atomic_blocks(text: str) -> list[str]:
    """Split cleaned Markdown into atomic blocks without breaking tables or list items."""
    lines = text.split("\n")
    blocks: list[str] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1
            continue

        # 1. Markdown table block (keep entire table intact)
        if _TABLE_LINE_RE.match(line):
            table_lines = [line]
            i += 1
            while i < n and _TABLE_LINE_RE.match(lines[i]):
                table_lines.append(lines[i])
                i += 1
            blocks.append("\n".join(table_lines))
            continue

        # 2. List item block (keep each list item + its continuation lines intact)
        if _LIST_ITEM_RE.match(line):
            item_lines = [line]
            i += 1
            while (
                i < n
                and lines[i].strip()
                and not _LIST_ITEM_RE.match(lines[i])
                and not _TABLE_LINE_RE.match(lines[i])
            ):
                item_lines.append(lines[i])
                i += 1
            blocks.append("\n".join(item_lines))
            continue

        # 3. Standard paragraph block
        para_lines = [line]
        i += 1
        while (
            i < n
            and lines[i].strip()
            and not _LIST_ITEM_RE.match(lines[i])
            and not _TABLE_LINE_RE.match(lines[i])
        ):
            para_lines.append(lines[i])
            i += 1
        blocks.append("\n".join(para_lines))

    return blocks


def _split_oversized_paragraph(block: str, max_chars: int) -> list[str]:
    """Split a single non-table, non-list paragraph at sentence boundaries only if oversized."""
    if len(block) <= max_chars or _contains_markdown_table(block):
        return [block]

    sentences = _SENTENCE_SPLIT_RE.split(block)
    if len(sentences) <= 1:
        return [block]

    parts: list[str] = []
    current = ""
    for sent in sentences:
        candidate = f"{current} {sent}".strip() if current else sent
        if current and len(candidate) > max_chars:
            parts.append(current)
            current = sent
        else:
            current = candidate
    if current:
        parts.append(current)
    return parts


def _build_stable_chunk_id(
    section: MarkdownSection,
    chunk_index: int,
    raw_text: str,
) -> str:
    doc_stem = Path(section.source_filename).stem
    sec_slug = re.sub(r"[^a-zA-Z0-9._-]+", "_", section.section_number or "0").strip("_")
    payload = "|".join(
        [
            section.source_path,
            section.knowledge_category,
            " > ".join(section.heading_path),
            str(chunk_index),
            raw_text,
        ]
    )
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:8]
    return f"{doc_stem}__{section.knowledge_category}__s{sec_slug}__c{chunk_index:03d}__{digest}"


def _format_context_prefix(section: MarkdownSection) -> str:
    path_str = " > ".join(section.heading_path) if section.heading_path else section.section_title
    sec_label = (
        f"Section {section.section_number}: {section.section_title}"
        if section.section_number and section.section_number != "0"
        else section.section_title
    )
    return f"Document: {section.doc_title} | {sec_label}\nPath: {path_str}"


def chunk_section(
    section: MarkdownSection,
    max_chars: int = 1200,
) -> list[DocumentChunk]:
    """Chunk a single MarkdownSection while preserving tables, rules, and section context."""
    if max_chars <= 0:
        raise ValueError("max_chars must be positive")

    raw_blocks = _split_into_atomic_blocks(section.cleaned_content)
    atomic_blocks: list[str] = []
    for blk in raw_blocks:
        if _LIST_ITEM_RE.match(blk) or _contains_markdown_table(blk):
            atomic_blocks.append(blk)
        else:
            atomic_blocks.extend(_split_oversized_paragraph(blk, max_chars=max_chars))

    grouped_bodies: list[str] = []
    current_blocks: list[str] = []
    current_len = 0

    for block in atomic_blocks:
        sep_len = 2 if current_blocks else 0
        if current_blocks and (current_len + sep_len + len(block)) > max_chars:
            grouped_bodies.append("\n\n".join(current_blocks))
            current_blocks = [block]
            current_len = len(block)
        else:
            current_blocks.append(block)
            current_len += sep_len + len(block)

    if current_blocks:
        grouped_bodies.append("\n\n".join(current_blocks))

    context_prefix = _format_context_prefix(section)
    total = len(grouped_bodies)
    chunks: list[DocumentChunk] = []

    for idx, body in enumerate(grouped_bodies):
        chunk_id = _build_stable_chunk_id(section, chunk_index=idx, raw_text=body)
        full_text = f"{context_prefix}\n\n{body}"
        chunk_lang = detect_language(f"{section.section_title}\n{body}")
        contains_table = _contains_markdown_table(body)

        chunks.append(
            DocumentChunk(
                chunk_id=chunk_id,
                text=full_text,
                raw_text=body,
                metadata={
                    "chunk_id": chunk_id,
                    "source_filename": section.source_filename,
                    "source_path": section.source_path,
                    "doc_title": section.doc_title,
                    "knowledge_category": section.knowledge_category,
                    "section_number": section.section_number,
                    "section_title": section.section_title,
                    "heading_level": section.heading_level,
                    "heading_path": list(section.heading_path),
                    "language": chunk_lang,
                    "chunk_index": idx,
                    "total_chunks_in_section": total,
                    "contains_table": contains_table,
                    "char_count": len(full_text),
                },
            )
        )

    return chunks


def chunk_document(
    document: ParsedMarkdownDocument,
    max_chars: int = 1200,
) -> list[DocumentChunk]:
    """Chunk all sections in a ParsedMarkdownDocument."""
    all_chunks: list[DocumentChunk] = []
    for section in document.sections:
        all_chunks.extend(chunk_section(section, max_chars=max_chars))
    return all_chunks


def ingest_markdown_file(
    file_path: Path | str,
    repo_root: Path | str | None = None,
    max_chars: int = 1200,
) -> list[DocumentChunk]:
    """Load, clean, and chunk a Markdown file into DocumentChunk objects."""
    document = load_markdown_document(file_path=file_path, repo_root=repo_root)
    return chunk_document(document=document, max_chars=max_chars)


def partition_chunks_by_category(
    chunks: list[DocumentChunk],
) -> dict[str, list[DocumentChunk]]:
    """Separate customer-facing business policy chunks from internal implementation chunks."""
    partitioned: dict[str, list[DocumentChunk]] = {
        "business_policy": [],
        "internal_implementation": [],
    }
    for chunk in chunks:
        cat = chunk.metadata.get("knowledge_category", "internal_implementation")
        partitioned.setdefault(cat, []).append(chunk)
    return partitioned
