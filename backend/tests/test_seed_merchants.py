from __future__ import annotations

import sys
import unittest
from pathlib import Path

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.data_pipeline.seed_merchants import (  # noqa: E402
    load_mock_merchants,
    seed_merchants,
)
from app.models.merchant import Merchant  # noqa: E402


class TestSeedMerchants(unittest.TestCase):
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

        Merchant.__table__.create(bind=self.engine, checkfirst=True)
        self.SessionLocal = sessionmaker(
            bind=self.engine,
            autoflush=False,
            expire_on_commit=False,
        )

    def tearDown(self) -> None:
        self.engine.dispose()

    def test_first_seed_inserts_seven_merchants(self) -> None:
        with self.SessionLocal() as db:
            summary = seed_merchants(db=db)
            self.assertEqual(summary.inserted, 7)
            self.assertEqual(summary.skipped, 0)
            self.assertEqual(summary.conflicts, 0)
            self.assertEqual(summary.validation_errors, 0)

            rows = db.scalars(select(Merchant).order_by(Merchant.id)).all()
            self.assertEqual(len(rows), 7)

            expected = {r["id"]: r for r in load_mock_merchants()}
            for row in rows:
                exp = expected[row.id]
                self.assertEqual(row.name, exp["name"])
                self.assertEqual(row.category_en, exp["category_en"])
                self.assertEqual(row.category_ar, exp["category_ar"])

    def test_second_seed_is_idempotent(self) -> None:
        with self.SessionLocal() as db:
            first = seed_merchants(db=db)
            self.assertEqual(first.inserted, 7)

            second = seed_merchants(db=db)
            self.assertEqual(second.inserted, 0)
            self.assertEqual(second.skipped, 7)
            self.assertEqual(second.conflicts, 0)
            self.assertEqual(second.validation_errors, 0)

            rows = db.scalars(select(Merchant)).all()
            self.assertEqual(len(rows), 7)

    def test_conflicting_existing_merchant_is_preserved(self) -> None:
        with self.SessionLocal() as db:
            db.add(
                Merchant(
                    id="M-01",
                    name="Custom StreamBox",
                    category_en="Media",
                    category_ar="وسائط",
                )
            )
            db.commit()

            summary = seed_merchants(db=db)
            self.assertEqual(summary.inserted, 6)
            self.assertEqual(summary.skipped, 0)
            self.assertEqual(summary.conflicts, 1)
            self.assertEqual(summary.validation_errors, 0)

            m01 = db.get(Merchant, "M-01")
            assert m01 is not None
            self.assertEqual(m01.name, "Custom StreamBox")
            self.assertEqual(m01.category_en, "Media")

    def test_atomic_validation_aborts_on_errors(self) -> None:
        mixed_records = [
            {
                "id": "M-10",
                "name": "Valid Merchant",
                "category_en": "Retail",
                "category_ar": "تجزئة",
            },
            {
                "id": "M-11",
                "name": "Missing Arabic Category",
                "category_en": "Retail",
                "category_ar": "",
            },
            {
                "id": "M" * 21,
                "name": "Too Long ID",
                "category_en": "Retail",
                "category_ar": "تجزئة",
            },
            {
                "id": "M-12",
                "name": "N" * 121,
                "category_en": "Retail",
                "category_ar": "تجزئة",
            },
        ]

        with self.SessionLocal() as db:
            summary = seed_merchants(db=db, records=mixed_records)
            self.assertEqual(summary.inserted, 0)
            self.assertEqual(summary.skipped, 0)
            self.assertEqual(summary.conflicts, 0)
            self.assertEqual(summary.validation_errors, 3)

            rows = db.scalars(select(Merchant)).all()
            self.assertEqual(len(rows), 0)

    def test_duplicate_id_in_source_aborts_atomically(self) -> None:
        dup_records = [
            {
                "id": "M-20",
                "name": "First",
                "category_en": "Retail",
                "category_ar": "تجزئة",
            },
            {
                "id": "M-20",
                "name": "Second",
                "category_en": "Retail",
                "category_ar": "تجزئة",
            },
        ]

        with self.SessionLocal() as db:
            summary = seed_merchants(db=db, records=dup_records)
            self.assertEqual(summary.inserted, 0)
            self.assertEqual(summary.validation_errors, 1)
            self.assertEqual(len(db.scalars(select(Merchant)).all()), 0)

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
                    seed_merchants(db=db)
                self.assertIn("merchants", str(ctx.exception))
        finally:
            bare_engine.dispose()


if __name__ == "__main__":
    unittest.main()
