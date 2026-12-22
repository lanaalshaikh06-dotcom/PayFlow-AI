from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

KnowledgeCategory = Literal["business_policy", "internal_implementation"]
LanguageCode = Literal["en", "ar", "mixed"]


@dataclass(frozen=True)
class MarkdownSection:
    """A single heading-scoped section extracted from a Markdown document."""

    doc_title: str
    source_filename: str
    source_path: str
    section_number: str
    section_title: str
    heading_level: int
    heading_path: tuple[str, ...]
    knowledge_category: KnowledgeCategory
    language: LanguageCode
    raw_content: str
    cleaned_content: str
    has_table: bool


@dataclass(frozen=True)
class ParsedMarkdownDocument:
    """Parsed representation of a Markdown source document."""

    doc_title: str
    source_filename: str
    source_path: str
    sections: tuple[MarkdownSection, ...]


@dataclass(frozen=True)
class DocumentChunk:
    """A structure-preserving text chunk ready for downstream indexing."""

    chunk_id: str
    text: str
    raw_text: str
    metadata: dict[str, Any] = field(default_factory=dict)
