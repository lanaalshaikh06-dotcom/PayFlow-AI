from __future__ import annotations

import logging
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import inspect, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import SessionLocal
from app.models.customer import Customer
from app.models.merchant import Merchant
from app.models.transaction import Transaction
from app.models.transaction_event import TransactionEvent

logger = logging.getLogger(__name__)

ALLOWED_TX_TYPES: frozenset[str] = frozenset(
    {
        "WALLET_TRANSFER",
        "WALLET_TOPUP",
        "MERCHANT_PAYMENT",
        "SUBSCRIPTION_PAYMENT",
        "REFUND",
    }
)
ALLOWED_DIRECTIONS: frozenset[str] = frozenset({"IN", "OUT"})
ALLOWED_TX_STATUSES: frozenset[str] = frozenset(
    {
        "CREATED",
        "PENDING",
        "PROCESSING",
        "COMPLETED",
        "FAILED",
        "CANCELLED",
        "REVERSED",
    }
)
ALLOWED_EVENT_SOURCES: frozenset[str] = frozenset(
    {"INTERNAL", "PROVIDER", "SYSTEM"}
)

TX_MAX_LENGTHS: dict[str, int] = {
    "id": 30,
    "customer_id": 20,
    "transaction_type": 30,
    "direction": 3,
    "currency": 3,
    "status": 20,
    "created_at": 40,
    "updated_at": 40,
    "merchant_id": 20,
    "reference": 100,
    "provider_reference": 100,
    "provider_status": 20,
    "refund_status": 20,
    "related_transaction_id": 30,
    "sender_name_en": 100,
    "sender_name_ar": 100,
    "sender_identifier": 100,
    "recipient_name_en": 100,
    "recipient_name_ar": 100,
    "recipient_identifier": 100,
}

TX_REQUIRED_STR_FIELDS: tuple[str, ...] = (
    "id",
    "customer_id",
    "transaction_type",
    "direction",
    "currency",
    "status",
    "created_at",
    "updated_at",
    "reference",
)

TX_OPTIONAL_STR_FIELDS: tuple[str, ...] = (
    "merchant_id",
    "provider_reference",
    "provider_status",
    "refund_status",
    "related_transaction_id",
    "sender_name_en",
    "sender_name_ar",
    "sender_identifier",
    "recipient_name_en",
    "recipient_name_ar",
    "recipient_identifier",
)

EVENT_MAX_LENGTHS: dict[str, int] = {
    "id": 50,
    "transaction_id": 30,
    "event_time": 40,
    "code": 40,
    "source": 20,
}

EVENT_REQUIRED_STR_FIELDS: tuple[str, ...] = (
    "id",
    "transaction_id",
    "event_time",
    "code",
    "source",
)

_MAX_NUMERIC_12_2 = Decimal("9999999999.99")


@dataclass
class TxSeedSummary:
    transactions_inserted: int = 0
    transactions_skipped: int = 0
    transactions_conflicts: int = 0
    events_inserted: int = 0
    events_skipped: int = 0
    events_conflicts: int = 0
    validation_errors: int = 0
    errors: list[str] = field(default_factory=list)


def _parse_non_negative_decimal(value: Any) -> Decimal | None:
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

    if not dec.is_finite() or dec < Decimal("0.00") or dec > _MAX_NUMERIC_12_2:
        return None
    exponent = dec.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -2:
        return None
    return dec.quantize(Decimal("0.01"))


def _validate_transaction(
    record: dict[str, Any],
    existing_customer_ids: set[str],
    existing_merchant_ids: set[str],
) -> list[str]:
    errors: list[str] = []
    tx_id = record.get("id", "<unknown>")

    for fname in TX_REQUIRED_STR_FIELDS:
        val = record.get(fname)
        if not isinstance(val, str) or not val.strip():
            errors.append(f"[{tx_id}] Missing or empty required field '{fname}'.")
            continue
        if len(val) > TX_MAX_LENGTHS[fname]:
            errors.append(
                f"[{tx_id}] Field '{fname}' exceeds max length {TX_MAX_LENGTHS[fname]}."
            )

    for fname in TX_OPTIONAL_STR_FIELDS:
        val = record.get(fname)
        if val is not None:
            if not isinstance(val, str) or not val.strip():
                errors.append(f"[{tx_id}] Optional field '{fname}' must be non-empty string or None.")
            elif len(val) > TX_MAX_LENGTHS[fname]:
                errors.append(
                    f"[{tx_id}] Field '{fname}' exceeds max length {TX_MAX_LENGTHS[fname]}."
                )

    tx_type = record.get("transaction_type")
    if isinstance(tx_type, str) and tx_type not in ALLOWED_TX_TYPES:
        errors.append(f"[{tx_id}] Invalid transaction_type '{tx_type}'.")

    direction = record.get("direction")
    if isinstance(direction, str) and direction not in ALLOWED_DIRECTIONS:
        errors.append(f"[{tx_id}] Invalid direction '{direction}'.")

    status = record.get("status")
    if isinstance(status, str) and status not in ALLOWED_TX_STATUSES:
        errors.append(f"[{tx_id}] Invalid status '{status}'.")

    if _parse_non_negative_decimal(record.get("amount")) is None:
        errors.append(f"[{tx_id}] Invalid non-negative Decimal(12,2) 'amount'.")
    if _parse_non_negative_decimal(record.get("fee", Decimal("0.00"))) is None:
        errors.append(f"[{tx_id}] Invalid non-negative Decimal(12,2) 'fee'.")

    cid = record.get("customer_id")
    if isinstance(cid, str) and cid not in existing_customer_ids:
        errors.append(f"[{tx_id}] Referenced customer_id '{cid}' does not exist.")

    mid = record.get("merchant_id")
    if mid is not None and isinstance(mid, str) and mid not in existing_merchant_ids:
        errors.append(f"[{tx_id}] Referenced merchant_id '{mid}' does not exist.")

    return errors


def _validate_event(
    record: dict[str, Any],
    known_tx_ids: set[str],
) -> list[str]:
    errors: list[str] = []
    ev_id = record.get("id", "<unknown>")

    for fname in EVENT_REQUIRED_STR_FIELDS:
        val = record.get(fname)
        if not isinstance(val, str) or not val.strip():
            errors.append(f"[{ev_id}] Missing or empty required event field '{fname}'.")
            continue
        if len(val) > EVENT_MAX_LENGTHS[fname]:
            errors.append(
                f"[{ev_id}] Event field '{fname}' exceeds max length {EVENT_MAX_LENGTHS[fname]}."
            )

    source = record.get("source")
    if isinstance(source, str) and source not in ALLOWED_EVENT_SOURCES:
        errors.append(f"[{ev_id}] Invalid event source '{source}'.")

    tx_id = record.get("transaction_id")
    if isinstance(tx_id, str) and tx_id not in known_tx_ids:
        errors.append(f"[{ev_id}] Event references unknown transaction_id '{tx_id}'.")

    return errors


def _topo_sort_transactions(records: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    """Order transactions so parent related_transaction_id rows are inserted first."""
    by_id = {r["id"]: r for r in records}
    visited: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=done
    ordered: list[dict[str, Any]] = []
    errors: list[str] = []

    def visit(tx_id: str) -> None:
        state = visited.get(tx_id, 0)
        if state == 2:
            return
        if state == 1:
            errors.append(f"[{tx_id}] Cycle detected in related_transaction_id.")
            return
        visited[tx_id] = 1
        rec = by_id[tx_id]
        parent_id = rec.get("related_transaction_id")
        if parent_id and parent_id in by_id:
            visit(parent_id)
        visited[tx_id] = 2
        ordered.append(rec)

    for rec in records:
        if visited.get(rec["id"], 0) == 0:
            visit(rec["id"])

    return ordered, errors


def _tx_has_conflict(existing: Transaction, rec: dict[str, Any]) -> bool:
    for col in TX_REQUIRED_STR_FIELDS + TX_OPTIONAL_STR_FIELDS:
        if getattr(existing, col) != rec.get(col):
            return True
    if Decimal(str(existing.amount)).quantize(Decimal("0.01")) != _parse_non_negative_decimal(rec["amount"]):
        return True
    if Decimal(str(existing.fee)).quantize(Decimal("0.01")) != _parse_non_negative_decimal(rec.get("fee", Decimal("0.00"))):
        return True
    return False


def _event_has_conflict(existing: TransactionEvent, rec: dict[str, Any]) -> bool:
    return any(getattr(existing, col) != rec[col] for col in EVENT_REQUIRED_STR_FIELDS)


def seed_transactions(
    transactions: list[dict[str, Any]],
    events: list[dict[str, Any]],
    db: Session | None = None,
) -> TxSeedSummary:
    """Seed transactions and transaction_events atomically and idempotently."""
    owns_session = db is None
    session = db if db is not None else SessionLocal()
    summary = TxSeedSummary()

    try:
        inspector = inspect(session.get_bind())
        for table_name in (
            Customer.__tablename__,
            Merchant.__tablename__,
            Transaction.__tablename__,
            TransactionEvent.__tablename__,
        ):
            if not inspector.has_table(table_name):
                raise RuntimeError(
                    f"Required table '{table_name}' does not exist."
                )

        existing_customer_ids = set(session.scalars(select(Customer.id)).all())
        existing_merchant_ids = set(session.scalars(select(Merchant.id)).all())
        existing_tx_ids = set(session.scalars(select(Transaction.id)).all())

        seen_tx_ids: set[str] = set()
        seen_refs: set[str] = set()
        valid_txs: list[dict[str, Any]] = []

        for rec in transactions:
            errs = _validate_transaction(rec, existing_customer_ids, existing_merchant_ids)
            tx_id = rec.get("id", "")
            ref = rec.get("reference", "")
            if isinstance(tx_id, str) and tx_id in seen_tx_ids:
                errs.append(f"[{tx_id}] Duplicate transaction ID in batch.")
            if isinstance(ref, str) and ref in seen_refs:
                errs.append(f"[{tx_id}] Duplicate reference '{ref}' in batch.")

            if errs:
                summary.validation_errors += len(errs)
                summary.errors.extend(errs)
                continue

            seen_tx_ids.add(tx_id)
            seen_refs.add(ref)
            norm = dict(rec)
            norm["amount"] = _parse_non_negative_decimal(rec["amount"])
            norm["fee"] = _parse_non_negative_decimal(rec.get("fee", Decimal("0.00")))
            valid_txs.append(norm)

        known_tx_ids = existing_tx_ids | seen_tx_ids
        for rec in valid_txs:
            rel_id = rec.get("related_transaction_id")
            if rel_id is not None and rel_id not in known_tx_ids:
                msg = f"[{rec['id']}] related_transaction_id '{rel_id}' does not exist."
                summary.validation_errors += 1
                summary.errors.append(msg)

        ordered_txs, cycle_errors = _topo_sort_transactions(valid_txs)
        if cycle_errors:
            summary.validation_errors += len(cycle_errors)
            summary.errors.extend(cycle_errors)

        seen_ev_ids: set[str] = set()
        valid_events: list[dict[str, Any]] = []
        for ev in events:
            errs = _validate_event(ev, known_tx_ids)
            ev_id = ev.get("id", "")
            if isinstance(ev_id, str) and ev_id in seen_ev_ids:
                errs.append(f"[{ev_id}] Duplicate event ID in batch.")
            if errs:
                summary.validation_errors += len(errs)
                summary.errors.extend(errs)
                continue
            seen_ev_ids.add(ev_id)
            valid_events.append(ev)

        if summary.validation_errors > 0:
            logger.error(
                "Aborting transaction seeding due to %d validation error(s).",
                summary.validation_errors,
            )
        else:
            for rec in ordered_txs:
                by_id = session.get(Transaction, rec["id"])
                by_ref = session.scalar(
                    select(Transaction).where(Transaction.reference == rec["reference"])
                )
                matches = [m for m in (by_id, by_ref) if m is not None]
                if matches:
                    if len({m.id for m in matches}) > 1 or _tx_has_conflict(matches[0], rec):
                        summary.transactions_conflicts += 1
                    else:
                        summary.transactions_skipped += 1
                    continue

                session.add(
                    Transaction(
                        id=rec["id"],
                        customer_id=rec["customer_id"],
                        transaction_type=rec["transaction_type"],
                        direction=rec["direction"],
                        amount=rec["amount"],
                        fee=rec["fee"],
                        currency=rec["currency"],
                        status=rec["status"],
                        created_at=rec["created_at"],
                        updated_at=rec["updated_at"],
                        merchant_id=rec.get("merchant_id"),
                        reference=rec["reference"],
                        provider_reference=rec.get("provider_reference"),
                        provider_status=rec.get("provider_status"),
                        refund_status=rec.get("refund_status"),
                        related_transaction_id=rec.get("related_transaction_id"),
                        sender_name_en=rec.get("sender_name_en"),
                        sender_name_ar=rec.get("sender_name_ar"),
                        sender_identifier=rec.get("sender_identifier"),
                        recipient_name_en=rec.get("recipient_name_en"),
                        recipient_name_ar=rec.get("recipient_name_ar"),
                        recipient_identifier=rec.get("recipient_identifier"),
                    )
                )
                summary.transactions_inserted += 1

            session.flush()

            for ev in valid_events:
                existing_ev = session.get(TransactionEvent, ev["id"])
                if existing_ev is not None:
                    if _event_has_conflict(existing_ev, ev):
                        summary.events_conflicts += 1
                    else:
                        summary.events_skipped += 1
                    continue

                session.add(
                    TransactionEvent(
                        id=ev["id"],
                        transaction_id=ev["transaction_id"],
                        event_time=ev["event_time"],
                        code=ev["code"],
                        source=ev["source"],
                    )
                )
                summary.events_inserted += 1

            session.commit()
    except SQLAlchemyError:
        session.rollback()
        raise
    finally:
        if owns_session:
            session.close()

    return summary
