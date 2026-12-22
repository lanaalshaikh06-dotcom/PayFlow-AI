from __future__ import annotations

import re

from app.rag.models import LanguageCode

# Arabic Unicode blocks: standard Arabic, Supplement, Extended-A, Presentation Forms A/B
_ARABIC_CHAR_RE = re.compile(
    r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]"
)
_ARABIC_WORD_RE = re.compile(
    r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]{2,}"
)
_LATIN_CHAR_RE = re.compile(r"[A-Za-z]")
_LATIN_WORD_RE = re.compile(r"[A-Za-z]{2,}")
_HORIZONTAL_RULE_RE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")

# Noise patterns that should not cause Arabic policy text to be misclassified as "mixed"
_CONTEXT_HEADER_LINE_RE = re.compile(r"^\s*(?:Document|Path)\s*:.*$", re.MULTILINE)
_BRACKET_TAG_RE = re.compile(r"\[[A-Za-z0-9._-]+(?:\s+v?\d+(?:\.\d+)*)?\]")
_POLICY_OR_ENTITY_ID_RE = re.compile(r"\b[A-Z]{1,10}(?:-[A-Z0-9]+)+\b")
_URL_RE = re.compile(r"https?://\S+")
_FILE_PATH_RE = re.compile(r"(?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+")
_VERSION_TOKEN_RE = re.compile(r"\bv\d+(?:\.\d+)*\b", re.IGNORECASE)
_CODE_SPAN_RE = re.compile(r"`[^`]+`")
_PRODUCT_BRAND_RE = re.compile(r"\bPayFlow(?:\s+Wallet|\s+AI)?\b", re.IGNORECASE)
_ALL_CAPS_ACRONYM_RE = re.compile(r"\b[A-Z]{2,6}\b")
_MD_HEADING_OR_TABLE_RE = re.compile(r"^\s*(?:#{1,6}\s+|\|.*\|)\s*$", re.MULTILINE)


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


def _strip_language_detection_noise(text: str) -> str:
    """Strip IDs, Markdown syntax, URLs, paths, acronyms, brand names, and metadata noise."""
    cleaned = _CONTEXT_HEADER_LINE_RE.sub(" ", text)
    cleaned = _CODE_SPAN_RE.sub(" ", cleaned)
    cleaned = _URL_RE.sub(" ", cleaned)
    cleaned = _FILE_PATH_RE.sub(" ", cleaned)
    cleaned = _BRACKET_TAG_RE.sub(" ", cleaned)
    cleaned = _POLICY_OR_ENTITY_ID_RE.sub(" ", cleaned)
    cleaned = _VERSION_TOKEN_RE.sub(" ", cleaned)
    cleaned = _PRODUCT_BRAND_RE.sub(" ", cleaned)
    cleaned = _ALL_CAPS_ACRONYM_RE.sub(" ", cleaned)
    cleaned = _MD_HEADING_OR_TABLE_RE.sub(" ", cleaned)
    return cleaned


def detect_language(text: str) -> LanguageCode:
    """Detect whether meaningful prose text is English ('en'), Arabic ('ar'), or bilingual ('mixed')."""
    filtered = _strip_language_detection_noise(text)
    arabic_chars = len(_ARABIC_CHAR_RE.findall(filtered))
    latin_chars = len(_LATIN_CHAR_RE.findall(filtered))
    arabic_words = len(_ARABIC_WORD_RE.findall(filtered))
    latin_words = len(_LATIN_WORD_RE.findall(filtered))

    # Require substantive prose in both scripts (not policy IDs/acronyms/brand names) for "mixed"
    if arabic_words >= 3 and latin_words >= 3:
        return "mixed"
    if arabic_chars >= 2 and arabic_chars >= latin_chars:
        return "ar"
    return "en"


def detect_chunk_language(body: str, fallback_title: str = "") -> LanguageCode:
    """Detect language primarily from meaningful chunk body text, falling back to title if needed."""
    filtered_body = _strip_language_detection_noise(body)
    body_ar = len(_ARABIC_CHAR_RE.findall(filtered_body))
    body_lat = len(_LATIN_CHAR_RE.findall(filtered_body))
    if body_ar >= 2 or body_lat >= 2:
        return detect_language(body)
    if fallback_title:
        return detect_language(fallback_title)
    return "en"
