from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from sqlalchemy import inspect, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import SessionLocal
from app.models.customer import Customer

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_MOCK_CUSTOMERS_PATH = (
    REPO_ROOT / "frontend" / "src" / "mock" / "customers.ts"
)

# Fixed UTC reference timestamp so `ago({ days: N })` in customers.ts resolves
# deterministically across repeated seeding runs (ensuring idempotency).
DEFAULT_REFERENCE_TIME = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)

ALLOWED_LANGUAGES: frozenset[str] = frozenset({"en", "ar"})

MAX_LENGTHS: dict[str, int] = {
    "id": 20,
    "name_en": 100,
    "name_ar": 100,
    "email": 255,
    "phone": 30,
    "wallet_id": 30,
    "joined_at": 40,
    "city_en": 100,
    "city_ar": 100,
    "preferred_language": 2,
}

REQUIRED_STRING_FIELDS: tuple[str, ...] = (
    "id",
    "name_en",
    "name_ar",
    "email",
    "phone",
    "wallet_id",
    "joined_at",
    "city_en",
    "city_ar",
    "preferred_language",
)

_MAX_NUMERIC_12_2 = Decimal("9999999999.99")
_MIN_NUMERIC_12_2 = Decimal("-9999999999.99")

_RETURN_ARRAY_RE = re.compile(
    r"export\s+function\s+createShowcaseCustomers\s*\([^)]*\)\s*:\s*Customer\[\]\s*\{\s*return\s*\[(.*?)\]\s*;\s*\}",
    re.DOTALL,
)
_CUSTOMER_OBJ_RE = re.compile(
    r"\{\s*(id\s*:.*?preferredLanguage\s*:[^}]*?)\}",
    re.DOTALL,
)
_STR_FIELD_RE = re.compile(
    r"\b(id|email|phone|walletId|preferredLanguage)\s*:\s*(['\"])((?:\\.|(?!\2).)*)\2"
)
_BILINGUAL_RE = re.compile(
    r"\b(name|city)\s*:\s*\{\s*"
    r"en\s*:\s*(['\"])((?:\\.|(?!\2).)*)\2\s*,\s*"
    r"ar\s*:\s*(['\"])((?:\\.|(?!\4).)*)\4\s*,?\s*\}",
    re.DOTALL,
)
_BALANCE_RE = re.compile(r"\bbalance\s*:\s*(-?\d+(?:\.\d+)?)")
_KYC_RE = re.compile(r"\bkycVerified\s*:\s*(true|false)")
_JOINED_AGO_RE = re.compile(r"\bjoinedAt\s*:\s*ago\(\s*\{\s*days\s*:\s*(\d+)\s*\}\s*\)")


@dataclass
class SeedSummary:
    inserted: int = 0
    skipped: int = 0
    conflicts: int = 0
    validation_errors: int = 0
    errors: list[str] = field(default_factory=list)


def _unescape_ts_string(value: str) -> str:
    return value.replace("\\'", "'").replace('\\"', '"').replace("\\\\", "\\")


def _resolve_ago_days(days: int, reference_time: datetime) -> str:
    ts = reference_time - timedelta(days=days)
    return ts.isoformat().replace("+00:00", "Z")


def load_mock_customers(
    source_path: Path = DEFAULT_MOCK_CUSTOMERS_PATH,
    reference_time: datetime = DEFAULT_REFERENCE_TIME,
) -> list[dict[str, Any]]:
    """Parse showcase customer records from the TypeScript mock file."""
    content = source_path.read_text(encoding="utf-8")
    array_match = _RETURN_ARRAY_RE.search(content)
    if not array_match:
        raise ValueError(
            f"Could not locate createShowcaseCustomers array in {source_path}"
        )

    array_body = array_match.group(1)
    records: list[dict[str, Any]] = []

    for obj_match in _CUSTOMER_OBJ_RE.finditer(array_body):
        block = obj_match.group(1)
        record: dict[str, Any] = {}

        for field_match in _STR_FIELD_RE.finditer(block):
            key = field_match.group(1)
            val = _unescape_ts_string(field_match.group(3))
            if key == "walletId":
                record["wallet_id"] = val
            elif key == "preferredLanguage":
                record["preferred_language"] = val
            else:
                record[key] = val

        for bi_match in _BILINGUAL_RE.finditer(block):
            prefix = bi_match.group(1)
            record[f"{prefix}_en"] = _unescape_ts_string(bi_match.group(3))
            record[f"{prefix}_ar"] = _unescape_ts_string(bi_match.group(5))

        bal_match = _BALANCE_RE.search(block)
        if bal_match:
            record["balance"] = Decimal(bal_match.group(1)).quantize(Decimal("0.01"))

        kyc_match = _KYC_RE.search(block)
        if kyc_match:
            record["kyc_verified"] = kyc_match.group(1) == "true"

        joined_match = _JOINED_AGO_RE.search(block)
        if joined_match:
            days = int(joined_match.group(1))
            record["joined_at"] = _resolve_ago_days(days, reference_time)

        records.append(record)

    if not records:
        raise ValueError(f"No customer records parsed from {source_path}")

    return records


def _parse_balance(value: Any) -> Decimal | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        dec = value
    elif isinstance(value, (int, float, str)):
        try:
            dec = Decimal(str(value))
        except InvalidOperation:
            return None
    else:
        return None

    if not dec.is_finite():
        return None

    exponent = dec.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -2:
        return None

    if dec < _MIN_NUMERIC_12_2 or dec > _MAX_NUMERIC_12_2:
        return None

    return dec.quantize(Decimal("0.01"))


def validate_customer_record(record: dict[str, Any]) -> list[str]:
    """Validate required fields, lengths, Decimal(12,2), and language constraint."""
    errors: list[str] = []
    record_id = record.get("id", "<unknown>")

    for field_name in REQUIRED_STRING_FIELDS:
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

    lang = record.get("preferred_language")
    if isinstance(lang, str) and lang.strip() and lang not in ALLOWED_LANGUAGES:
        errors.append(
            f"[{record_id}] Invalid preferred_language '{lang}'. "
            f"Allowed: {sorted(ALLOWED_LANGUAGES)}."
        )

    if "kyc_verified" not in record or not isinstance(record["kyc_verified"], bool):
        errors.append(
            f"[{record_id}] Field 'kyc_verified' must be a boolean."
        )

    if "balance" not in record or _parse_balance(record["balance"]) is None:
        errors.append(
            f"[{record_id}] Field 'balance' must be a valid Decimal(12, 2) "
            f"with at most 2 decimal places."
        )

    return errors


def _has_conflict(existing: Customer, record: dict[str, Any]) -> bool:
    for col in REQUIRED_STRING_FIELDS:
        if getattr(existing, col) != record[col]:
            return True
    if bool(existing.kyc_verified) != bool(record["kyc_verified"]):
        return True
    existing_balance = Decimal(str(existing.balance)).quantize(Decimal("0.01"))
    incoming_balance = _parse_balance(record["balance"])
    if existing_balance != incoming_balance:
        return True
    return False


def seed_customers(
    db: Session | None = None,
    records: list[dict[str, Any]] | None = None,
    source_path: Path = DEFAULT_MOCK_CUSTOMERS_PATH,
    reference_time: datetime = DEFAULT_REFERENCE_TIME,
) -> SeedSummary:
    """Seed customers atomically and idempotently without overwriting existing rows."""
    owns_session = db is None
    session = db if db is not None else SessionLocal()
    summary = SeedSummary()

    try:
        if not inspect(session.get_bind()).has_table(Customer.__tablename__):
            raise RuntimeError(
                f"Required table '{Customer.__tablename__}' does not exist. "
                "Create database tables before running seed_customers."
            )

        source_records = (
            records
            if records is not None
            else load_mock_customers(source_path, reference_time)
        )

        seen_ids: set[str] = set()
        seen_emails: set[str] = set()
        seen_wallets: set[str] = set()
        normalized_records: list[dict[str, Any]] = []

        for record in source_records:
            record_errors = validate_customer_record(record)
            cus_id = record.get("id", "")
            email = record.get("email", "")
            wallet_id = record.get("wallet_id", "")

            if isinstance(cus_id, str) and cus_id and cus_id in seen_ids:
                record_errors.append(
                    f"[{cus_id}] Duplicate customer ID in source data."
                )
            if isinstance(email, str) and email and email in seen_emails:
                record_errors.append(
                    f"[{cus_id or '<unknown>'}] Duplicate email '{email}' in source data."
                )
            if isinstance(wallet_id, str) and wallet_id and wallet_id in seen_wallets:
                record_errors.append(
                    f"[{cus_id or '<unknown>'}] Duplicate wallet_id '{wallet_id}' in source data."
                )

            if record_errors:
                summary.validation_errors += len(record_errors)
                summary.errors.extend(record_errors)
                continue

            seen_ids.add(cus_id)
            seen_emails.add(email)
            seen_wallets.add(wallet_id)

            normalized = dict(record)
            normalized["balance"] = _parse_balance(record["balance"])
            normalized_records.append(normalized)

        if summary.validation_errors > 0:
            logger.error(
                "Aborting customer seeding due to %d validation error(s).",
                summary.validation_errors,
            )
        else:
            for record in normalized_records:
                by_id = session.get(Customer, record["id"])
                by_email = session.scalar(
                    select(Customer).where(Customer.email == record["email"])
                )
                by_wallet = session.scalar(
                    select(Customer).where(Customer.wallet_id == record["wallet_id"])
                )

                matches = [m for m in (by_id, by_email, by_wallet) if m is not None]
                if matches:
                    matched_ids = {m.id for m in matches}
                    if len(matched_ids) > 1:
                        logger.warning(
                            "Conflict detected for customer '%s' / email '%s' / "
                            "wallet_id '%s': identifiers belong to different "
                            "existing records (%s). Skipping.",
                            record["id"],
                            record["email"],
                            record["wallet_id"],
                            sorted(matched_ids),
                        )
                        summary.conflicts += 1
                    else:
                        existing = matches[0]
                        if _has_conflict(existing, record):
                            logger.warning(
                                "Conflict detected for existing customer '%s': "
                                "existing record differs from seed data. "
                                "Skipping without overwriting.",
                                existing.id,
                            )
                            summary.conflicts += 1
                        else:
                            summary.skipped += 1
                    continue

                customer = Customer(
                    id=record["id"],
                    name_en=record["name_en"],
                    name_ar=record["name_ar"],
                    email=record["email"],
                    phone=record["phone"],
                    wallet_id=record["wallet_id"],
                    balance=record["balance"],
                    kyc_verified=record["kyc_verified"],
                    joined_at=record["joined_at"],
                    city_en=record["city_en"],
                    city_ar=record["city_ar"],
                    preferred_language=record["preferred_language"],
                )
                session.add(customer)
                summary.inserted += 1

            session.commit()
    except SQLAlchemyError:
        session.rollback()
        raise
    finally:
        if owns_session:
            session.close()

    print(
        f"Customer seeding summary: "
        f"inserted={summary.inserted}, "
        f"skipped={summary.skipped}, "
        f"conflicts={summary.conflicts}, "
        f"validation_errors={summary.validation_errors}"
    )
    for err in summary.errors:
        print(f"  - Validation error: {err}")

    return summary


if __name__ == "__main__":
    seed_customers()
