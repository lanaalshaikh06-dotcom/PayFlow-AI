from __future__ import annotations

import re

from app.rag.models import LanguageCode

# Arabic Unicode blocks: standard Arabic, Supplement, Extended-A, Presentation Forms A/B
_ARABIC_CHAR_RE = re.compile(
    r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]"
)
_LATIN_CHAR_RE = re.compile(r"[A-Za-z]")
_HORIZONTAL_RULE_RE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")


def clean_markdown_text(text: str) -> str:
    """Normalize line endings and whitespace while preserving tables, rules, and Arabic/English text."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned_lines: list[str] = []

    for line in normalized.split("\n"):
        stripped_right = line.rstrip()
        if _HORIZONTAL_RULE_RE.match(stripped_right):
            continue
        cleaned_lines.append(stripped_right)

    joined = "\n".join(cleaned_lines)
    joined = re.sub(r"\n{3,}", "\n\n", joined)
    return joined.strip()


def detect_language(text: str) -> LanguageCode:
    """Detect whether text is English ('en'), Arabic ('ar'), or bilingual ('mixed')."""
    arabic_count = len(_ARABIC_CHAR_RE.findall(text))
    latin_count = len(_LATIN_CHAR_RE.findall(text))

    if arabic_count >= 2 and latin_count >= 2:
        return "mixed"
    if arabic_count >= 2:
        return "ar"
    return "en"
