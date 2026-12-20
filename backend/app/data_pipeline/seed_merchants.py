from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import inspect
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import SessionLocal
from app.models.merchant import Merchant

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_MOCK_MERCHANTS_PATH = (
    REPO_ROOT / "frontend" / "src" / "mock" / "merchants.ts"
)

MAX_LENGTHS: dict[str, int] = {
    "id": 20,
    "name": 120,
    "category_en": 100,
    "category_ar": 100,
}

REQUIRED_FIELDS: tuple[str, ...] = (
    "id",
    "name",
    "category_en",
    "category_ar",
)

_MERCHANT_ARRAY_RE = re.compile(
    r"export\s+const\s+merchants(?:\s*:\s*Merchant\[\])?\s*=\s*\[(.*?)\]\s*;",
    re.DOTALL,
)
_MERCHANT_OBJ_RE = re.compile(r"\{([^{}]*\{[^{}]*\}[^{}]*)\}", re.DOTALL)
_FIELD_RE = re.compile(
    r"\b(id|name)\s*:\s*(['\"])((?:\\.|(?!\2).)*)\2"
)
_CATEGORY_RE = re.compile(
    r"\bcategory\s*:\s*\{\s*"
    r"en\s*:\s*(['\"])((?:\\.|(?!\1).)*)\1\s*,\s*"
    r"ar\s*:\s*(['\"])((?:\\.|(?!\3).)*)\3\s*,?\s*\}",
    re.DOTALL,
)


@dataclass
class SeedSummary:
    inserted: int = 0
    skipped: int = 0
    conflicts: int = 0
    validation_errors: int = 0
    errors: list[str] = field(default_factory=list)


def _unescape_ts_string(value: str) -> str:
    return value.replace("\\'", "'").replace('\\"', '"').replace("\\\\", "\\")


def load_mock_merchants(
    source_path: Path = DEFAULT_MOCK_MERCHANTS_PATH,
) -> list[dict[str, str]]:
    """Parse merchant records from the TypeScript mock file."""
    content = source_path.read_text(encoding="utf-8")
    array_match = _MERCHANT_ARRAY_RE.search(content)
    if not array_match:
        raise ValueError(
            f"Could not locate merchants array in {source_path}"
        )

    array_body = array_match.group(1)
    records: list[dict[str, str]] = []

    for obj_match in _MERCHANT_OBJ_RE.finditer(array_body):
        block = obj_match.group(1)
        record: dict[str, str] = {}

        for field_match in _FIELD_RE.finditer(block):
            key = field_match.group(1)
            val = _unescape_ts_string(field_match.group(3))
            record[key] = val

        cat_match = _CATEGORY_RE.search(block)
        if cat_match:
            record["category_en"] = _unescape_ts_string(cat_match.group(2))
            record["category_ar"] = _unescape_ts_string(cat_match.group(4))

        records.append(record)

    if not records:
        raise ValueError(f"No merchant records parsed from {source_path}")

    return records


def validate_merchant_record(record: dict[str, Any]) -> list[str]:
    """Validate required fields, bilingual categories, and string lengths."""
    errors: list[str] = []
    record_id = record.get("id", "<unknown>")

    for field_name in REQUIRED_FIELDS:
        value = record.get(field_name)
        if not isinstance(value, str) or not value.strip():
            errors.append(
                f"[{record_id}] Missing or empty required field '{field_name}'."
            )
            continue

        max_len = MAX_LENGTHS[field_name]
        if len(value) > max_len:
            errors.append(
                f"[{record_id}] Field '{field_name}' exceeds max length "
                f"{max_len} (got {len(value)})."
            )

    return errors


def _has_conflict(existing: Merchant, record: dict[str, str]) -> bool:
    return any(
        getattr(existing, col) != record[col]
        for col in REQUIRED_FIELDS
    )


def seed_merchants(
    db: Session | None = None,
    records: list[dict[str, str]] | None = None,
    source_path: Path = DEFAULT_MOCK_MERCHANTS_PATH,
) -> SeedSummary:
    """Seed merchants atomically and idempotently without overwriting existing rows."""
    owns_session = db is None
    session = db if db is not None else SessionLocal()
    summary = SeedSummary()

    try:
        if not inspect(session.get_bind()).has_table(Merchant.__tablename__):
            raise RuntimeError(
                f"Required table '{Merchant.__tablename__}' does not exist. "
                "Create database tables before running seed_merchants."
            )

        source_records = (
            records if records is not None else load_mock_merchants(source_path)
        )

        seen_ids: set[str] = set()
        valid_records: list[dict[str, str]] = []

        for record in source_records:
            record_errors = validate_merchant_record(record)
            merchant_id = record.get("id", "")

            if isinstance(merchant_id, str) and merchant_id and merchant_id in seen_ids:
                record_errors.append(
                    f"[{merchant_id}] Duplicate merchant ID in source data."
                )

            if record_errors:
                summary.validation_errors += len(record_errors)
                summary.errors.extend(record_errors)
                continue

            seen_ids.add(merchant_id)
            valid_records.append(record)

        if summary.validation_errors > 0:
            logger.error(
                "Aborting merchant seeding due to %d validation error(s).",
                summary.validation_errors,
            )
        else:
            for record in valid_records:
                existing = session.get(Merchant, record["id"])
                if existing is not None:
                    if _has_conflict(existing, record):
                        logger.warning(
                            "Conflict detected for existing merchant '%s': "
                            "existing record differs from seed data. "
                            "Skipping without overwriting.",
                            existing.id,
                        )
                        summary.conflicts += 1
                    else:
                        summary.skipped += 1
                    continue

                merchant = Merchant(
                    id=record["id"],
                    name=record["name"],
                    category_en=record["category_en"],
                    category_ar=record["category_ar"],
                )
                session.add(merchant)
                summary.inserted += 1

            session.commit()
    except SQLAlchemyError:
        session.rollback()
        raise
    finally:
        if owns_session:
            session.close()

    print(
        f"Merchant seeding summary: "
        f"inserted={summary.inserted}, "
        f"skipped={summary.skipped}, "
        f"conflicts={summary.conflicts}, "
        f"validation_errors={summary.validation_errors}"
    )
    for err in summary.errors:
        print(f"  - Validation error: {err}")

    return summary


if __name__ == "__main__":
    seed_merchants()
