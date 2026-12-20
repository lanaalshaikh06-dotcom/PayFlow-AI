from __future__ import annotations

import sys
import unittest
from decimal import Decimal
from pathlib import Path

from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.data_pipeline.seed_all import run_seed_pipeline  # noqa: E402
from app.data_pipeline.seed_complaints import seed_complaints  # noqa: E402
from app.data_pipeline.seed_customers import seed_customers  # noqa: E402
from app.data_pipeline.seed_employees import seed_employees  # noqa: E402
from app.data_pipeline.seed_merchants import seed_merchants  # noqa: E402
from app.data_pipeline.seed_transactions import seed_transactions  # noqa: E402
from app.database.base import Base  # noqa: E402
import app.models  # noqa: F401, E402
from app.models.complaint import Complaint  # noqa: E402
from app.models.complaint_activity import ComplaintActivity  # noqa: E402
from app.models.customer import Customer  # noqa: E402
from app.models.employee import Employee  # noqa: E402
from app.models.merchant import Merchant  # noqa: E402
from app.models.transaction import Transaction  # noqa: E402
from app.models.transaction_event import TransactionEvent  # noqa: E402


class TestSeedPipeline(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

        @event.listens_for(self.engine, "connect")
        def _enable_fk(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        Base.metadata.create_all(bind=self.engine)
        self.SessionLocal = sessionmaker(
            bind=self.engine,
            autoflush=False,
            expire_on_commit=False,
        )

    def tearDown(self) -> None:
        self.engine.dispose()

    def test_full_pipeline_populates_and_is_idempotent(self) -> None:
        with self.SessionLocal() as db:
            first = run_seed_pipeline(db=db)
            self.assertEqual(first.employees.inserted, 6)
            self.assertEqual(first.merchants.inserted, 7)
            self.assertEqual(first.customers.inserted, 24)
            self.assertGreaterEqual(first.transactions.transactions_inserted, 200)
            self.assertGreater(first.transactions.events_inserted, 0)
            self.assertEqual(first.complaints.complaints_inserted, 90)
            self.assertGreater(first.complaints.activities_inserted, 0)
            self.assertEqual(first.transactions.validation_errors, 0)
            self.assertEqual(first.complaints.validation_errors, 0)

            fk_violations = db.execute(text("PRAGMA foreign_key_check")).fetchall()
            self.assertEqual(fk_violations, [])

            # Verify related_transaction_id references valid parent transactions
            tx_ids = set(db.scalars(select(Transaction.id)).all())
            related_txs = db.scalars(
                select(Transaction).where(Transaction.related_transaction_id.is_not(None))
            ).all()
            self.assertGreater(len(related_txs), 0)
            for child in related_txs:
                self.assertIn(child.related_transaction_id, tx_ids)

            # Verify all events reference existing transactions
            event_tx_ids = set(db.scalars(select(TransactionEvent.transaction_id)).all())
            self.assertTrue(event_tx_ids.issubset(tx_ids))

            # Second run must be completely idempotent
            second = run_seed_pipeline(db=db)
            self.assertEqual(second.employees.inserted, 0)
            self.assertEqual(second.employees.skipped, 6)
            self.assertEqual(second.merchants.inserted, 0)
            self.assertEqual(second.merchants.skipped, 7)
            self.assertEqual(second.customers.inserted, 0)
            self.assertEqual(second.customers.skipped, 24)
            self.assertEqual(second.transactions.transactions_inserted, 0)
            self.assertEqual(second.transactions.events_inserted, 0)
            self.assertEqual(second.complaints.complaints_inserted, 0)
            self.assertEqual(second.complaints.activities_inserted, 0)

    def test_existing_test_customer_is_preserved(self) -> None:
        with self.SessionLocal() as db:
            db.add(
                Customer(
                    id="CUS-TEST-001",
                    name_en="Test Customer",
                    name_ar="عميل اختبار",
                    email="test.customer@payflow.example",
                    phone="+000 555 0000",
                    wallet_id="WAL-000000",
                    balance=Decimal("100.00"),
                    kyc_verified=True,
                    joined_at="2025-01-01T00:00:00Z",
                    city_en="Amman",
                    city_ar="عمّان",
                    preferred_language="en",
                )
            )
            db.commit()

            summary = run_seed_pipeline(db=db)
            self.assertEqual(summary.customers.inserted, 24)
            self.assertEqual(len(db.scalars(select(Customer)).all()), 25)
            test_cus = db.get(Customer, "CUS-TEST-001")
            self.assertIsNotNone(test_cus)
            assert test_cus is not None
            self.assertEqual(test_cus.email, "test.customer@payflow.example")

    def test_related_transaction_ordering_and_atomic_validation(self) -> None:
        with self.SessionLocal() as db:
            seed_merchants(db=db)
            seed_customers(
                db=db,
                records=[
                    {
                        "id": "CUS-9001",
                        "name_en": "Alice",
                        "name_ar": "أليس",
                        "email": "alice@example.com",
                        "phone": "+000 555 9001",
                        "wallet_id": "WAL-900001",
                        "balance": Decimal("100.00"),
                        "kyc_verified": True,
                        "joined_at": "2025-01-01T00:00:00Z",
                        "city_en": "Amman",
                        "city_ar": "عمّان",
                        "preferred_language": "en",
                    }
                ],
            )

            # Child refund appears before parent in list -> topo sort must handle it
            child_first = [
                {
                    "id": "TX-CHILD",
                    "customer_id": "CUS-9001",
                    "transaction_type": "REFUND",
                    "direction": "IN",
                    "amount": Decimal("10.00"),
                    "fee": Decimal("0.00"),
                    "currency": "USD",
                    "status": "COMPLETED",
                    "created_at": "2025-02-02T00:00:00Z",
                    "updated_at": "2025-02-02T00:00:00Z",
                    "merchant_id": "M-01",
                    "reference": "PFR-900002",
                    "related_transaction_id": "TX-PARENT",
                },
                {
                    "id": "TX-PARENT",
                    "customer_id": "CUS-9001",
                    "transaction_type": "MERCHANT_PAYMENT",
                    "direction": "OUT",
                    "amount": Decimal("10.00"),
                    "fee": Decimal("0.00"),
                    "currency": "USD",
                    "status": "COMPLETED",
                    "created_at": "2025-02-01T00:00:00Z",
                    "updated_at": "2025-02-01T00:00:00Z",
                    "merchant_id": "M-01",
                    "reference": "PFR-900001",
                },
            ]
            events = [
                {
                    "id": "TX-PARENT-E1",
                    "transaction_id": "TX-PARENT",
                    "event_time": "2025-02-01T00:00:00Z",
                    "code": "CREATED",
                    "source": "INTERNAL",
                }
            ]
            res = seed_transactions(child_first, events, db=db)
            self.assertEqual(res.transactions_inserted, 2)
            self.assertEqual(res.events_inserted, 1)

            # Invalid event referencing missing transaction must abort whole batch
            bad_batch_tx = [
                {
                    "id": "TX-GOOD",
                    "customer_id": "CUS-9001",
                    "transaction_type": "WALLET_TOPUP",
                    "direction": "IN",
                    "amount": Decimal("25.00"),
                    "fee": Decimal("0.00"),
                    "currency": "USD",
                    "status": "COMPLETED",
                    "created_at": "2025-02-03T00:00:00Z",
                    "updated_at": "2025-02-03T00:00:00Z",
                    "reference": "PFR-900003",
                }
            ]
            bad_events = [
                {
                    "id": "TX-BAD-E1",
                    "transaction_id": "TX-NONEXISTENT",
                    "event_time": "2025-02-03T00:00:00Z",
                    "code": "CREATED",
                    "source": "INTERNAL",
                }
            ]
            aborted = seed_transactions(bad_batch_tx, bad_events, db=db)
            self.assertEqual(aborted.transactions_inserted, 0)
            self.assertEqual(aborted.validation_errors, 1)
            self.assertIsNone(db.get(Transaction, "TX-GOOD"))

    def test_transaction_and_complaint_conflicts_preserved(self) -> None:
        with self.SessionLocal() as db:
            seed_employees(db=db)
            seed_merchants(db=db)
            seed_customers(
                db=db,
                records=[
                    {
                        "id": "CUS-9001",
                        "name_en": "Alice",
                        "name_ar": "أليس",
                        "email": "alice@example.com",
                        "phone": "+000 555 9001",
                        "wallet_id": "WAL-900001",
                        "balance": Decimal("100.00"),
                        "kyc_verified": True,
                        "joined_at": "2025-01-01T00:00:00Z",
                        "city_en": "Amman",
                        "city_ar": "عمّان",
                        "preferred_language": "en",
                    }
                ],
            )
            db.add(
                Transaction(
                    id="TX-CONF",
                    customer_id="CUS-9001",
                    transaction_type="WALLET_TOPUP",
                    direction="IN",
                    amount=Decimal("99.00"),
                    fee=Decimal("0.00"),
                    currency="USD",
                    status="COMPLETED",
                    created_at="2025-02-01T00:00:00Z",
                    updated_at="2025-02-01T00:00:00Z",
                    reference="PFR-CONF-1",
                )
            )
            db.add(
                Complaint(
                    id="C-CONF",
                    customer_id="CUS-9001",
                    category="OTHER",
                    description="Original description",
                    original_language="en",
                    status="NEW",
                    priority="P3_NORMAL",
                    channel="PORTAL",
                    created_at="2025-02-01T00:00:00Z",
                    updated_at="2025-02-01T00:00:00Z",
                    ai_review_status="PENDING",
                )
            )
            db.commit()

            tx_res = seed_transactions(
                transactions=[
                    {
                        "id": "TX-CONF",
                        "customer_id": "CUS-9001",
                        "transaction_type": "WALLET_TOPUP",
                        "direction": "IN",
                        "amount": Decimal("50.00"),
                        "fee": Decimal("0.00"),
                        "currency": "USD",
                        "status": "COMPLETED",
                        "created_at": "2025-02-01T00:00:00Z",
                        "updated_at": "2025-02-01T00:00:00Z",
                        "reference": "PFR-CONF-1",
                    }
                ],
                events=[],
                db=db,
            )
            self.assertEqual(tx_res.transactions_inserted, 0)
            self.assertEqual(tx_res.transactions_conflicts, 1)
            self.assertEqual(db.get(Transaction, "TX-CONF").amount, Decimal("99.00"))

            comp_res = seed_complaints(
                complaints=[
                    {
                        "id": "C-CONF",
                        "customer_id": "CUS-9001",
                        "category": "OTHER",
                        "description": "Modified description",
                        "original_language": "en",
                        "status": "NEW",
                        "priority": "P3_NORMAL",
                        "channel": "PORTAL",
                        "created_at": "2025-02-01T00:00:00Z",
                        "updated_at": "2025-02-01T00:00:00Z",
                        "ai_review_status": "PENDING",
                    }
                ],
                activities=[],
                db=db,
            )
            self.assertEqual(comp_res.complaints_inserted, 0)
            self.assertEqual(comp_res.complaints_conflicts, 1)
            self.assertEqual(db.get(Complaint, "C-CONF").description, "Original description")


if __name__ == "__main__":
    unittest.main()
