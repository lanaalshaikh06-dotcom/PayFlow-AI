from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

from app.rag.cleaner import clean_markdown_text, detect_language
from app.rag.models import (
    KnowledgeCategory,
    MarkdownSection,
    ParsedMarkdownDocument,
)

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_SECTION_NUM_RE = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+(.+)$")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_TABLE_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?\s*$")

# Sections 1-7 in docs/business_specification.md define customer-facing & operational
# business policies; sections 8-15 define internal system/implementation requirements.
_BUSINESS_POLICY_TOP_SECTIONS = frozenset({"1", "2", "3", "4", "5", "6", "7"})


def classify_knowledge_category(section_number: str) -> KnowledgeCategory:
    """Separate customer-facing business policies from internal implementation specs."""
    if not section_number:
        return "internal_implementation"
    top_section = section_number.split(".", 1)[0]
    if top_section in _BUSINESS_POLICY_TOP_SECTIONS:
        return "business_policy"
    return "internal_implementation"


def _parse_heading_number_and_title(raw_heading: str) -> tuple[str, str]:
    match = _SECTION_NUM_RE.match(raw_heading.strip())
    if match:
        return match.group(1), match.group(2).strip()
    return "", raw_heading.strip()


def _contains_markdown_table(text: str) -> bool:
    lines = text.splitlines()
    for idx in range(1, len(lines)):
        if "|" in lines[idx - 1] and _TABLE_SEP_RE.match(lines[idx]):
            return True
    return False


def load_markdown_document(
    file_path: Path | str,
    repo_root: Path | str | None = None,
    category_classifier: Callable[[str], KnowledgeCategory] = classify_knowledge_category,
) -> ParsedMarkdownDocument:
    """Load a Markdown file and parse it into hierarchy-aware sections."""
    path = Path(file_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Markdown document not found: {path}")

    raw_text = path.read_text(encoding="utf-8")
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")

    if repo_root is not None:
        root_path = Path(repo_root).resolve()
        try:
            source_path = path.relative_to(root_path).as_posix()
        except ValueError:
            source_path = path.name
    else:
        source_path = path.name

    source_filename = path.name

    # Stack entries: (heading_level, display_heading, section_number)
    heading_stack: list[tuple[int, str, str]] = []
    sections: list[MarkdownSection] = []

    current_level = 0
    current_raw_heading = ""
    current_sec_num = "0"
    current_sec_title = path.stem
    current_heading_path: tuple[str, ...] = ()
    current_lines: list[str] = []
    doc_title: str | None = None
    in_fence = False

    def _flush_section() -> None:
        raw_body = "\n".join(current_lines).strip()
        cleaned_body = clean_markdown_text(raw_body)
        if not cleaned_body:
            return
        title_for_lang = f"{current_sec_title}\n{cleaned_body}"
        sections.append(
            MarkdownSection(
                doc_title=doc_title or current_sec_title,
                source_filename=source_filename,
                source_path=source_path,
                section_number=current_sec_num,
                section_title=current_sec_title,
                heading_level=current_level,
                heading_path=current_heading_path,
                knowledge_category=category_classifier(current_sec_num),
                language=detect_language(title_for_lang),
                raw_content=raw_body,
                cleaned_content=cleaned_body,
                has_table=_contains_markdown_table(cleaned_body),
            )
        )

    for line in normalized.split("\n"):
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            current_lines.append(line)
            continue

        heading_match = None if in_fence else _HEADING_RE.match(line)
        if heading_match is None:
            current_lines.append(line)
            continue

        # Flush previous section before starting new heading
        if current_level > 0:
            _flush_section()

        level = len(heading_match.group(1))
        raw_heading = heading_match.group(2).strip()
        explicit_num, clean_title = _parse_heading_number_and_title(raw_heading)

        if doc_title is None and level == 1:
            doc_title = clean_title

        while heading_stack and heading_stack[-1][0] >= level:
            heading_stack.pop()

        # Inherit nearest ancestor section number if this subheading is unnumbered
        if explicit_num:
            effective_num = explicit_num
        elif heading_stack:
            effective_num = heading_stack[-1][2]
        else:
            effective_num = "0"

        heading_stack.append((level, raw_heading, effective_num))

        current_level = level
        current_raw_heading = raw_heading
        current_sec_num = effective_num
        current_sec_title = clean_title
        current_heading_path = tuple(entry[1] for entry in heading_stack)
        current_lines = []

    if current_level > 0:
        _flush_section()

    resolved_doc_title = doc_title or path.stem
    return ParsedMarkdownDocument(
        doc_title=resolved_doc_title,
        source_filename=source_filename,
        source_path=source_path,
        sections=tuple(sections),
    )
