from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import SessionLocal
from app.models.employee import Employee

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_MOCK_EMPLOYEES_PATH = (
    REPO_ROOT / "frontend" / "src" / "mock" / "employees.ts"
)

ALLOWED_ROLES: frozenset[str] = frozenset(
    {
        "SUPPORT_AGENT",
        "SENIOR_SUPPORT_AGENT",
        "PAYMENT_OPS_ANALYST",
        "PAYMENT_OPS_LEAD",
        "SECURITY_ANALYST",
        "SUPPORT_SUPERVISOR",
    }
)

ALLOWED_TEAMS: frozenset[str] = frozenset(
    {
        "CUSTOMER_SUPPORT",
        "PAYMENT_OPERATIONS",
        "SECURITY",
        "DISPUTES",
    }
)

ALLOWED_ROLES_BY_TEAM: dict[str, frozenset[str]] = {
    "CUSTOMER_SUPPORT": frozenset(
        {
            "SUPPORT_AGENT",
            "SENIOR_SUPPORT_AGENT",
            "SUPPORT_SUPERVISOR",
        }
    ),
    "PAYMENT_OPERATIONS": frozenset(
        {
            "PAYMENT_OPS_ANALYST",
            "PAYMENT_OPS_LEAD",
        }
    ),
    "SECURITY": frozenset(
        {
            "SECURITY_ANALYST",
        }
    ),
}

MAX_LENGTHS: dict[str, int] = {
    "id": 20,
    "name_en": 100,
    "name_ar": 100,
    "role": 40,
    "team": 40,
    "email": 255,
}

REQUIRED_FIELDS: tuple[str, ...] = (
    "id",
    "name_en",
    "name_ar",
    "role",
    "team",
    "email",
)

_EMPLOYEE_ARRAY_RE = re.compile(
    r"export\s+const\s+employees(?:\s*:\s*Employee\[\])?\s*=\s*\[(.*?)\]\s*;",
    re.DOTALL,
)
_EMPLOYEE_OBJ_RE = re.compile(r"\{([^{}]*\{[^{}]*\}[^{}]*)\}", re.DOTALL)
_FIELD_RE = re.compile(
    r"(id|role|team|email)\s*:\s*(['\"])((?:\\.|(?!\2).)*)\2"
)
_NAME_RE = re.compile(
    r"name\s*:\s*\{\s*"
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


def load_mock_employees(
    source_path: Path = DEFAULT_MOCK_EMPLOYEES_PATH,
) -> list[dict[str, str]]:
    """Parse employee records from the TypeScript mock file."""
    content = source_path.read_text(encoding="utf-8")
    array_match = _EMPLOYEE_ARRAY_RE.search(content)
    if not array_match:
        raise ValueError(
            f"Could not locate employees array in {source_path}"
        )

    array_body = array_match.group(1)
    records: list[dict[str, str]] = []

    for obj_match in _EMPLOYEE_OBJ_RE.finditer(array_body):
        block = obj_match.group(1)
        record: dict[str, str] = {}

        for field_match in _FIELD_RE.finditer(block):
            key = field_match.group(1)
            val = _unescape_ts_string(field_match.group(3))
            record[key] = val

        name_match = _NAME_RE.search(block)
        if name_match:
            record["name_en"] = _unescape_ts_string(name_match.group(2))
            record["name_ar"] = _unescape_ts_string(name_match.group(4))

        records.append(record)

    if not records:
        raise ValueError(f"No employee records parsed from {source_path}")

    return records


def validate_employee_record(record: dict[str, Any]) -> list[str]:
    """Validate required fields, lengths, and allowed role/team values."""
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

    role = record.get("role")
    if isinstance(role, str) and role.strip() and role not in ALLOWED_ROLES:
        errors.append(
            f"[{record_id}] Invalid role '{role}'. "
            f"Allowed: {sorted(ALLOWED_ROLES)}."
        )

    team = record.get("team")
    if isinstance(team, str) and team.strip() and team not in ALLOWED_TEAMS:
        errors.append(
            f"[{record_id}] Invalid team '{team}'. "
            f"Allowed: {sorted(ALLOWED_TEAMS)}."
        )

    if (
        isinstance(role, str)
        and isinstance(team, str)
        and role in ALLOWED_ROLES
        and team in ALLOWED_TEAMS
    ):
        supported_roles = ALLOWED_ROLES_BY_TEAM.get(team)
        if supported_roles is None:
            errors.append(
                f"[{record_id}] Unsupported role/team combination "
                f"('{role}', '{team}'): team '{team}' has no supported roles defined yet."
            )
        elif role not in supported_roles:
            errors.append(
                f"[{record_id}] Role '{role}' is incompatible with team '{team}'. "
                f"Allowed roles for '{team}': {sorted(supported_roles)}."
            )

    return errors


def _has_conflict(existing: Employee, record: dict[str, str]) -> bool:
    return any(
        getattr(existing, col) != record[col]
        for col in REQUIRED_FIELDS
    )


def seed_employees(
    db: Session | None = None,
    records: list[dict[str, str]] | None = None,
    source_path: Path = DEFAULT_MOCK_EMPLOYEES_PATH,
) -> SeedSummary:
    """Seed employees idempotently without overwriting existing records."""
    owns_session = db is None
    session = db if db is not None else SessionLocal()
    summary = SeedSummary()

    try:
        Employee.__table__.create(bind=session.get_bind(), checkfirst=True)
        source_records = (
            records if records is not None else load_mock_employees(source_path)
        )

        seen_ids: set[str] = set()
        seen_emails: set[str] = set()
        valid_records: list[dict[str, str]] = []

        for record in source_records:
            record_errors = validate_employee_record(record)
            emp_id = record.get("id", "")
            email = record.get("email", "")

            if emp_id and emp_id in seen_ids:
                record_errors.append(
                    f"[{emp_id}] Duplicate employee ID in source data."
                )
            if email and email in seen_emails:
                record_errors.append(
                    f"[{emp_id or '<unknown>'}] Duplicate email '{email}' in source data."
                )

            if record_errors:
                summary.validation_errors += len(record_errors)
                summary.errors.extend(record_errors)
                continue

            seen_ids.add(emp_id)
            seen_emails.add(email)
            valid_records.append(record)

        if summary.validation_errors > 0:
            logger.error(
                "Aborting employee seeding due to %d validation error(s).",
                summary.validation_errors,
            )
        else:
            for record in valid_records:
                existing_by_id = session.get(Employee, record["id"])
                existing_by_email = session.scalar(
                    select(Employee).where(Employee.email == record["email"])
                )

                if existing_by_id is not None or existing_by_email is not None:
                    if (
                        existing_by_id is not None
                        and existing_by_email is not None
                        and existing_by_id.id != existing_by_email.id
                    ):
                        logger.warning(
                            "Conflict detected for employee '%s' / email '%s': "
                            "ID and email belong to different existing records. Skipping.",
                            record["id"],
                            record["email"],
                        )
                        summary.conflicts += 1
                    else:
                        existing = (
                            existing_by_id
                            if existing_by_id is not None
                            else existing_by_email
                        )
                        assert existing is not None
                        if _has_conflict(existing, record):
                            logger.warning(
                                "Conflict detected for existing employee '%s' "
                                "(email '%s'): existing record differs from seed data. "
                                "Skipping without overwriting.",
                                existing.id,
                                existing.email,
                            )
                            summary.conflicts += 1
                        else:
                            summary.skipped += 1
                    continue

                employee = Employee(
                    id=record["id"],
                    name_en=record["name_en"],
                    name_ar=record["name_ar"],
                    role=record["role"],
                    team=record["team"],
                    email=record["email"],
                )
                session.add(employee)
                summary.inserted += 1

            session.commit()
    except SQLAlchemyError:
        session.rollback()
        raise
    finally:
        if owns_session:
            session.close()

    print(
        f"Employee seeding summary: "
        f"inserted={summary.inserted}, "
        f"skipped={summary.skipped}, "
        f"conflicts={summary.conflicts}, "
        f"validation_errors={summary.validation_errors}"
    )
    for err in summary.errors:
        print(f"  - Validation error: {err}")

    return summary


if __name__ == "__main__":
    seed_employees()
