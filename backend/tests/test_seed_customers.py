from __future__ import annotations

import sys
import unittest
from decimal import Decimal
from pathlib import Path

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.data_pipeline.seed_customers import (  # noqa: E402
    load_mock_customers,
    seed_customers,
)
from app.models.customer import Customer  # noqa: E402


class TestSeedCustomers(unittest.TestCase):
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

        Customer.__table__.create(bind=self.engine, checkfirst=True)
        self.SessionLocal = sessionmaker(
            bind=self.engine,
            autoflush=False,
            expire_on_commit=False,
        )

    def tearDown(self) -> None:
        self.engine.dispose()

    def test_first_seed_inserts_six_customers(self) -> None:
        with self.SessionLocal() as db:
            summary = seed_customers(db=db)
            self.assertEqual(summary.inserted, 6)
            self.assertEqual(summary.skipped, 0)
            self.assertEqual(summary.conflicts, 0)
            self.assertEqual(summary.validation_errors, 0)

            rows = db.scalars(select(Customer).order_by(Customer.id)).all()
            self.assertEqual(len(rows), 6)

            expected = {r["id"]: r for r in load_mock_customers()}
            for row in rows:
                exp = expected[row.id]
                self.assertEqual(row.name_en, exp["name_en"])
                self.assertEqual(row.name_ar, exp["name_ar"])
                self.assertEqual(row.email, exp["email"])
                self.assertEqual(row.phone, exp["phone"])
                self.assertEqual(row.wallet_id, exp["wallet_id"])
                self.assertEqual(row.balance, exp["balance"])
                self.assertEqual(row.kyc_verified, exp["kyc_verified"])
                self.assertEqual(row.joined_at, exp["joined_at"])
                self.assertEqual(row.city_en, exp["city_en"])
                self.assertEqual(row.city_ar, exp["city_ar"])
                self.assertEqual(row.preferred_language, exp["preferred_language"])

    def test_second_seed_is_idempotent(self) -> None:
        with self.SessionLocal() as db:
            first = seed_customers(db=db)
            self.assertEqual(first.inserted, 6)

            second = seed_customers(db=db)
            self.assertEqual(second.inserted, 0)
            self.assertEqual(second.skipped, 6)
            self.assertEqual(second.conflicts, 0)
            self.assertEqual(second.validation_errors, 0)

            rows = db.scalars(select(Customer)).all()
            self.assertEqual(len(rows), 6)

    def test_conflicting_existing_customer_is_preserved(self) -> None:
        with self.SessionLocal() as db:
            db.add(
                Customer(
                    id="CUS-1001",
                    name_en="Custom Layla",
                    name_ar="ليلى مخصصة",
                    email="custom.layla@example.com",
                    phone="+000 555 9999",
                    wallet_id="WAL-999999",
                    balance=Decimal("50.00"),
                    kyc_verified=True,
                    joined_at="2025-01-01T00:00:00Z",
                    city_en="Amman",
                    city_ar="عمّان",
                    preferred_language="ar",
                )
            )
            db.commit()

            summary = seed_customers(db=db)
            self.assertEqual(summary.inserted, 5)
            self.assertEqual(summary.skipped, 0)
            self.assertEqual(summary.conflicts, 1)
            self.assertEqual(summary.validation_errors, 0)

            cus = db.get(Customer, "CUS-1001")
            assert cus is not None
            self.assertEqual(cus.name_en, "Custom Layla")
            self.assertEqual(cus.email, "custom.layla@example.com")
            self.assertEqual(cus.balance, Decimal("50.00"))

    def test_cross_record_id_email_wallet_collisions_reported(self) -> None:
        with self.SessionLocal() as db:
            db.add(
                Customer(
                    id="CUS-1001",
                    name_en="Row One",
                    name_ar="واحد",
                    email="row1@example.com",
                    phone="+000 555 0001",
                    wallet_id="WAL-000001",
                    balance=Decimal("10.00"),
                    kyc_verified=True,
                    joined_at="2025-01-01T00:00:00Z",
                    city_en="Amman",
                    city_ar="عمّان",
                    preferred_language="en",
                )
            )
            db.add(
                Customer(
                    id="CUS-9002",
                    name_en="Row Two",
                    name_ar="اثنان",
                    email="layla.haddad@example.com",
                    phone="+000 555 0002",
                    wallet_id="WAL-000002",
                    balance=Decimal("20.00"),
                    kyc_verified=True,
                    joined_at="2025-01-01T00:00:00Z",
                    city_en="Cairo",
                    city_ar="القاهرة",
                    preferred_language="ar",
                )
            )
            db.add(
                Customer(
                    id="CUS-9003",
                    name_en="Row Three",
                    name_ar="ثلاثة",
                    email="row3@example.com",
                    phone="+000 555 0003",
                    wallet_id="WAL-100245",
                    balance=Decimal("30.00"),
                    kyc_verified=True,
                    joined_at="2025-01-01T00:00:00Z",
                    city_en="Dubai",
                    city_ar="دبي",
                    preferred_language="en",
                )
            )
            db.commit()

            summary = seed_customers(db=db)
            self.assertEqual(summary.inserted, 5)
            self.assertEqual(summary.skipped, 0)
            self.assertEqual(summary.conflicts, 1)
            self.assertEqual(summary.validation_errors, 0)

    def test_atomic_validation_aborts_on_errors(self) -> None:
        mixed_records = [
            {
                "id": "CUS-2001",
                "name_en": "Valid Customer",
                "name_ar": "عميل صالح",
                "email": "valid.cus@example.com",
                "phone": "+000 555 0201",
                "wallet_id": "WAL-200001",
                "balance": Decimal("-15.50"),
                "kyc_verified": True,
                "joined_at": "2025-01-01T00:00:00Z",
                "city_en": "Amman",
                "city_ar": "عمّان",
                "preferred_language": "en",
            },
            {
                "id": "CUS-2002",
                "name_en": "Bad Language",
                "name_ar": "لغة غير صالحة",
                "email": "badlang@example.com",
                "phone": "+000 555 0202",
                "wallet_id": "WAL-200002",
                "balance": Decimal("100.00"),
                "kyc_verified": True,
                "joined_at": "2025-01-01T00:00:00Z",
                "city_en": "Amman",
                "city_ar": "عمّان",
                "preferred_language": "fr",
            },
            {
                "id": "CUS-2003",
                "name_en": "Bad Scale",
                "name_ar": "رقم غير صالح",
                "email": "badscale@example.com",
                "phone": "+000 555 0203",
                "wallet_id": "WAL-200003",
                "balance": Decimal("10.123"),
                "kyc_verified": True,
                "joined_at": "2025-01-01T00:00:00Z",
                "city_en": "Amman",
                "city_ar": "عمّان",
                "preferred_language": "ar",
            },
            {
                "id": "C" * 21,
                "name_en": "Long ID",
                "name_ar": "معرف طويل",
                "email": "long@example.com",
                "phone": "+000 555 0204",
                "wallet_id": "WAL-200004",
                "balance": Decimal("10.00"),
                "kyc_verified": True,
                "joined_at": "2025-01-01T00:00:00Z",
                "city_en": "Amman",
                "city_ar": "عمّان",
                "preferred_language": "en",
            },
        ]

        with self.SessionLocal() as db:
            summary = seed_customers(db=db, records=mixed_records)
            self.assertEqual(summary.inserted, 0)
            self.assertEqual(summary.skipped, 0)
            self.assertEqual(summary.conflicts, 0)
            self.assertEqual(summary.validation_errors, 3)

            rows = db.scalars(select(Customer)).all()
            self.assertEqual(len(rows), 0)

    def test_duplicate_id_email_wallet_in_source_aborts_atomically(self) -> None:
        dup_records = [
            {
                "id": "CUS-3001",
                "name_en": "First",
                "name_ar": "الأول",
                "email": "dup@example.com",
                "phone": "+000 555 0301",
                "wallet_id": "WAL-300001",
                "balance": Decimal("10.00"),
                "kyc_verified": True,
                "joined_at": "2025-01-01T00:00:00Z",
                "city_en": "Amman",
                "city_ar": "عمّان",
                "preferred_language": "en",
            },
            {
                "id": "CUS-3001",
                "name_en": "Second",
                "name_ar": "الثاني",
                "email": "dup@example.com",
                "phone": "+000 555 0302",
                "wallet_id": "WAL-300001",
                "balance": Decimal("20.00"),
                "kyc_verified": True,
                "joined_at": "2025-01-01T00:00:00Z",
                "city_en": "Amman",
                "city_ar": "عمّان",
                "preferred_language": "ar",
            },
        ]

        with self.SessionLocal() as db:
            summary = seed_customers(db=db, records=dup_records)
            self.assertEqual(summary.inserted, 0)
            self.assertEqual(summary.validation_errors, 3)
            self.assertEqual(len(db.scalars(select(Customer)).all()), 0)

    def test_negative_balance_is_allowed_when_valid(self) -> None:
        record = [
            {
                "id": "CUS-4001",
                "name_en": "Negative Balance",
                "name_ar": "رصيد سالب",
                "email": "neg@example.com",
                "phone": "+000 555 0401",
                "wallet_id": "WAL-400001",
                "balance": Decimal("-25.50"),
                "kyc_verified": True,
                "joined_at": "2025-01-01T00:00:00Z",
                "city_en": "Amman",
                "city_ar": "عمّان",
                "preferred_language": "en",
            }
        ]
        with self.SessionLocal() as db:
            summary = seed_customers(db=db, records=record)
            self.assertEqual(summary.inserted, 1)
            self.assertEqual(summary.validation_errors, 0)

    def test_missing_table_fails_clearly(self) -> None:
        bare_engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        BareSession = sessionmaker(bind=bare_engine)
        try:
            with BareSession() as db:
                with self.assertRaises(RuntimeError) as ctx:
                    seed_customers(db=db)
                self.assertIn("customers", str(ctx.exception))
        finally:
            bare_engine.dispose()


if __name__ == "__main__":
    unittest.main()
