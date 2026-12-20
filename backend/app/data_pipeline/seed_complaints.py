from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import inspect, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import SessionLocal
from app.models.complaint import Complaint
from app.models.complaint_activity import ComplaintActivity
from app.models.customer import Customer
from app.models.employee import Employee
from app.models.transaction import Transaction

logger = logging.getLogger(__name__)

ALLOWED_CATEGORIES: frozenset[str] = frozenset(
    {
        "DELAYED_TRANSFER",
        "DUPLICATE_CHARGE",
        "UNAUTHORIZED_TRANSACTION",
        "FAILED_PAYMENT",
        "MISSING_REFUND",
        "INCORRECT_RECIPIENT",
        "UNEXPECTED_SUBSCRIPTION_CHARGE",
        "ACCOUNT_ACCESS",
        "UNEXPECTED_FEE",
        "OTHER",
    }
)
ALLOWED_STATUSES: frozenset[str] = frozenset(
    {
        "NEW",
        "AWAITING_INFORMATION",
        "ASSIGNED",
        "UNDER_INVESTIGATION",
        "RESOLVED",
        "CLOSED",
    }
)
ALLOWED_PRIORITIES: frozenset[str] = frozenset(
    {"P1_CRITICAL", "P2_HIGH", "P3_NORMAL"}
)
ALLOWED_LANGUAGES: frozenset[str] = frozenset({"en", "ar"})
ALLOWED_CHANNELS: frozenset[str] = frozenset({"PORTAL", "ASSISTANT"})
ALLOWED_AI_REVIEW_STATUSES: frozenset[str] = frozenset(
    {"PENDING", "ACCEPTED", "OVERRIDDEN"}
)
ALLOWED_ESCALATION_TEAMS: frozenset[str] = frozenset(
    {"PAYMENT_OPERATIONS", "SECURITY", "DISPUTES"}
)

ALLOWED_ACTOR_KINDS: frozenset[str] = frozenset(
    {"CUSTOMER", "EMPLOYEE", "SYSTEM"}
)
ALLOWED_VISIBILITIES: frozenset[str] = frozenset({"INTERNAL", "CUSTOMER"})
ALLOWED_ACTIVITY_TYPES: frozenset[str] = frozenset(
    {
        "CREATED",
        "STATUS_CHANGED",
        "ASSIGNED",
        "NOTE",
        "INFO_REQUESTED",
        "CUSTOMER_REPLY",
        "ESCALATED",
        "RESOLVED",
        "AI_REVIEWED",
    }
)

COMPLAINT_MAX_LENGTHS: dict[str, int] = {
    "id": 30,
    "customer_id": 20,
    "category": 40,
    "original_language": 2,
    "related_transaction_id": 30,
    "status": 30,
    "priority": 20,
    "assignee_id": 20,
    "escalated_to": 30,
    "channel": 20,
    "created_at": 40,
    "updated_at": 40,
    "resolved_at": 40,
    "ai_review_status": 20,
    "reviewed_by": 20,
    "reviewed_at": 40,
    "final_category": 40,
    "final_priority": 20,
}

COMPLAINT_REQUIRED_STR_FIELDS: tuple[str, ...] = (
    "id",
    "customer_id",
    "category",
    "description",
    "original_language",
    "status",
    "priority",
    "channel",
    "created_at",
    "updated_at",
    "ai_review_status",
)

COMPLAINT_OPTIONAL_STR_FIELDS: tuple[str, ...] = (
    "description_translation",
    "related_transaction_id",
    "assignee_id",
    "escalated_to",
    "resolved_at",
    "resolution",
    "reviewed_by",
    "reviewed_at",
    "final_category",
    "final_priority",
)

ACTIVITY_MAX_LENGTHS: dict[str, int] = {
    "id": 50,
    "complaint_id": 30,
    "occurred_at": 40,
    "activity_type": 30,
    "actor_kind": 20,
    "actor_id": 30,
    "visibility": 20,
    "from_status": 30,
    "to_status": 30,
    "assignee_id": 20,
    "team": 30,
    "category": 40,
    "priority": 20,
}

ACTIVITY_REQUIRED_STR_FIELDS: tuple[str, ...] = (
    "id",
    "complaint_id",
    "occurred_at",
    "activity_type",
    "actor_kind",
    "visibility",
)

ACTIVITY_OPTIONAL_STR_FIELDS: tuple[str, ...] = (
    "actor_id",
    "message",
    "from_status",
    "to_status",
    "assignee_id",
    "team",
    "category",
    "priority",
)


@dataclass
class ComplaintSeedSummary:
    complaints_inserted: int = 0
    complaints_skipped: int = 0
    complaints_conflicts: int = 0
    activities_inserted: int = 0
    activities_skipped: int = 0
    activities_conflicts: int = 0
    validation_errors: int = 0
    errors: list[str] = field(default_factory=list)


def _validate_complaint(
    rec: dict[str, Any],
    existing_customer_ids: set[str],
    existing_tx_ids: set[str],
    existing_employee_ids: set[str],
) -> list[str]:
    errors: list[str] = []
    cid = rec.get("id", "<unknown>")

    for fname in COMPLAINT_REQUIRED_STR_FIELDS:
        val = rec.get(fname)
        if not isinstance(val, str) or not val.strip():
            errors.append(f"[{cid}] Missing or empty required field '{fname}'.")
            continue
        max_len = COMPLAINT_MAX_LENGTHS.get(fname)
        if max_len is not None and len(val) > max_len:
            errors.append(f"[{cid}] Field '{fname}' exceeds max length {max_len}.")

    for fname in COMPLAINT_OPTIONAL_STR_FIELDS:
        val = rec.get(fname)
        if val is not None:
            if not isinstance(val, str) or not val.strip():
                errors.append(f"[{cid}] Optional field '{fname}' must be non-empty string or None.")
                continue
            max_len = COMPLAINT_MAX_LENGTHS.get(fname)
            if max_len is not None and len(val) > max_len:
                errors.append(f"[{cid}] Field '{fname}' exceeds max length {max_len}.")

    if rec.get("category") not in ALLOWED_CATEGORIES:
        errors.append(f"[{cid}] Invalid category '{rec.get('category')}'.")
    if rec.get("status") not in ALLOWED_STATUSES:
        errors.append(f"[{cid}] Invalid status '{rec.get('status')}'.")
    if rec.get("priority") not in ALLOWED_PRIORITIES:
        errors.append(f"[{cid}] Invalid priority '{rec.get('priority')}'.")
    if rec.get("original_language") not in ALLOWED_LANGUAGES:
        errors.append(f"[{cid}] Invalid original_language '{rec.get('original_language')}'.")
    if rec.get("channel") not in ALLOWED_CHANNELS:
        errors.append(f"[{cid}] Invalid channel '{rec.get('channel')}'.")
    if rec.get("ai_review_status") not in ALLOWED_AI_REVIEW_STATUSES:
        errors.append(f"[{cid}] Invalid ai_review_status '{rec.get('ai_review_status')}'.")
    if rec.get("escalated_to") is not None and rec.get("escalated_to") not in ALLOWED_ESCALATION_TEAMS:
        errors.append(f"[{cid}] Invalid escalated_to '{rec.get('escalated_to')}'.")

    if rec.get("customer_id") not in existing_customer_ids:
        errors.append(f"[{cid}] Referenced customer_id '{rec.get('customer_id')}' does not exist.")
    rel_tx = rec.get("related_transaction_id")
    if rel_tx is not None and rel_tx not in existing_tx_ids:
        errors.append(f"[{cid}] Referenced related_transaction_id '{rel_tx}' does not exist.")
    assignee_id = rec.get("assignee_id")
    if assignee_id is not None and assignee_id not in existing_employee_ids:
        errors.append(f"[{cid}] Referenced assignee_id '{assignee_id}' does not exist.")
    reviewed_by = rec.get("reviewed_by")
    if reviewed_by is not None and reviewed_by not in existing_employee_ids:
        errors.append(f"[{cid}] Referenced reviewed_by '{reviewed_by}' does not exist.")

    return errors


def _validate_activity(
    rec: dict[str, Any],
    known_complaint_ids: set[str],
    existing_employee_ids: set[str],
) -> list[str]:
    errors: list[str] = []
    aid = rec.get("id", "<unknown>")

    for fname in ACTIVITY_REQUIRED_STR_FIELDS:
        val = rec.get(fname)
        if not isinstance(val, str) or not val.strip():
            errors.append(f"[{aid}] Missing or empty required activity field '{fname}'.")
            continue
        max_len = ACTIVITY_MAX_LENGTHS.get(fname)
        if max_len is not None and len(val) > max_len:
            errors.append(f"[{aid}] Activity field '{fname}' exceeds max length {max_len}.")

    for fname in ACTIVITY_OPTIONAL_STR_FIELDS:
        val = rec.get(fname)
        if val is not None:
            if not isinstance(val, str) or not val.strip():
                errors.append(f"[{aid}] Optional activity field '{fname}' must be non-empty string or None.")
                continue
            max_len = ACTIVITY_MAX_LENGTHS.get(fname)
            if max_len is not None and len(val) > max_len:
                errors.append(f"[{aid}] Activity field '{fname}' exceeds max length {max_len}.")

    if rec.get("actor_kind") not in ALLOWED_ACTOR_KINDS:
        errors.append(f"[{aid}] Invalid actor_kind '{rec.get('actor_kind')}'.")
    if rec.get("visibility") not in ALLOWED_VISIBILITIES:
        errors.append(f"[{aid}] Invalid visibility '{rec.get('visibility')}'.")
    if rec.get("activity_type") not in ALLOWED_ACTIVITY_TYPES:
        errors.append(f"[{aid}] Invalid activity_type '{rec.get('activity_type')}'.")
    if rec.get("complaint_id") not in known_complaint_ids:
        errors.append(f"[{aid}] Referenced complaint_id '{rec.get('complaint_id')}' does not exist.")

    assignee_id = rec.get("assignee_id")
    if assignee_id is not None and assignee_id not in existing_employee_ids:
        errors.append(f"[{aid}] Referenced activity assignee_id '{assignee_id}' does not exist.")

    return errors


def _complaint_has_conflict(existing: Complaint, rec: dict[str, Any]) -> bool:
    for col in COMPLAINT_REQUIRED_STR_FIELDS + COMPLAINT_OPTIONAL_STR_FIELDS:
        if getattr(existing, col) != rec.get(col):
            return True
    return False


def _activity_has_conflict(existing: ComplaintActivity, rec: dict[str, Any]) -> bool:
    for col in ACTIVITY_REQUIRED_STR_FIELDS + ACTIVITY_OPTIONAL_STR_FIELDS:
        if getattr(existing, col) != rec.get(col):
            return True
    return False


def seed_complaints(
    complaints: list[dict[str, Any]],
    activities: list[dict[str, Any]],
    db: Session | None = None,
) -> ComplaintSeedSummary:
    """Seed complaints and complaint_activities atomically and idempotently."""
    owns_session = db is None
    session = db if db is not None else SessionLocal()
    summary = ComplaintSeedSummary()

    try:
        inspector = inspect(session.get_bind())
        for table_name in (
            Customer.__tablename__,
            Employee.__tablename__,
            Transaction.__tablename__,
            Complaint.__tablename__,
            ComplaintActivity.__tablename__,
        ):
            if not inspector.has_table(table_name):
                raise RuntimeError(f"Required table '{table_name}' does not exist.")

        existing_customer_ids = set(session.scalars(select(Customer.id)).all())
        existing_employee_ids = set(session.scalars(select(Employee.id)).all())
        existing_tx_ids = set(session.scalars(select(Transaction.id)).all())
        existing_complaint_ids = set(session.scalars(select(Complaint.id)).all())

        seen_complaint_ids: set[str] = set()
        valid_complaints: list[dict[str, Any]] = []
        for rec in complaints:
            errs = _validate_complaint(
                rec,
                existing_customer_ids,
                existing_tx_ids,
                existing_employee_ids,
            )
            cid = rec.get("id", "")
            if isinstance(cid, str) and cid in seen_complaint_ids:
                errs.append(f"[{cid}] Duplicate complaint ID in batch.")
            if errs:
                summary.validation_errors += len(errs)
                summary.errors.extend(errs)
                continue
            seen_complaint_ids.add(cid)
            valid_complaints.append(rec)

        known_complaint_ids = existing_complaint_ids | seen_complaint_ids
        seen_activity_ids: set[str] = set()
        valid_activities: list[dict[str, Any]] = []
        for act in activities:
            errs = _validate_activity(act, known_complaint_ids, existing_employee_ids)
            aid = act.get("id", "")
            if isinstance(aid, str) and aid in seen_activity_ids:
                errs.append(f"[{aid}] Duplicate activity ID in batch.")
            if errs:
                summary.validation_errors += len(errs)
                summary.errors.extend(errs)
                continue
            seen_activity_ids.add(aid)
            valid_activities.append(act)

        if summary.validation_errors > 0:
            logger.error(
                "Aborting complaint seeding due to %d validation error(s).",
                summary.validation_errors,
            )
        else:
            for rec in valid_complaints:
                existing = session.get(Complaint, rec["id"])
                if existing is not None:
                    if _complaint_has_conflict(existing, rec):
                        summary.complaints_conflicts += 1
                    else:
                        summary.complaints_skipped += 1
                    continue

                session.add(
                    Complaint(
                        id=rec["id"],
                        customer_id=rec["customer_id"],
                        category=rec["category"],
                        description=rec["description"],
                        original_language=rec["original_language"],
                        description_translation=rec.get("description_translation"),
                        related_transaction_id=rec.get("related_transaction_id"),
                        status=rec["status"],
                        priority=rec["priority"],
                        assignee_id=rec.get("assignee_id"),
                        escalated_to=rec.get("escalated_to"),
                        channel=rec["channel"],
                        created_at=rec["created_at"],
                        updated_at=rec["updated_at"],
                        resolved_at=rec.get("resolved_at"),
                        resolution=rec.get("resolution"),
                        ai_review_status=rec["ai_review_status"],
                        reviewed_by=rec.get("reviewed_by"),
                        reviewed_at=rec.get("reviewed_at"),
                        final_category=rec.get("final_category"),
                        final_priority=rec.get("final_priority"),
                    )
                )
                summary.complaints_inserted += 1

            session.flush()

            for act in valid_activities:
                existing_act = session.get(ComplaintActivity, act["id"])
                if existing_act is not None:
                    if _activity_has_conflict(existing_act, act):
                        summary.activities_conflicts += 1
                    else:
                        summary.activities_skipped += 1
                    continue

                session.add(
                    ComplaintActivity(
                        id=act["id"],
                        complaint_id=act["complaint_id"],
                        occurred_at=act["occurred_at"],
                        activity_type=act["activity_type"],
                        actor_kind=act["actor_kind"],
                        actor_id=act.get("actor_id"),
                        visibility=act["visibility"],
                        message=act.get("message"),
                        from_status=act.get("from_status"),
                        to_status=act.get("to_status"),
                        assignee_id=act.get("assignee_id"),
                        team=act.get("team"),
                        category=act.get("category"),
                        priority=act.get("priority"),
                    )
                )
                summary.activities_inserted += 1

            session.commit()
    except SQLAlchemyError:
        session.rollback()
        raise
    finally:
        if owns_session:
            session.close()

    return summary
