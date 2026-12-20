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

from app.data_pipeline.seed_employees import (  # noqa: E402
    load_mock_employees,
    seed_employees,
)
from app.models.employee import Employee  # noqa: E402


class TestSeedEmployees(unittest.TestCase):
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

        Employee.__table__.create(bind=self.engine, checkfirst=True)
        self.SessionLocal = sessionmaker(
            bind=self.engine,
            autoflush=False,
            expire_on_commit=False,
        )

    def tearDown(self) -> None:
        self.engine.dispose()

    def test_first_seed_inserts_six_employees(self) -> None:
        with self.SessionLocal() as db:
            summary = seed_employees(db=db)
            self.assertEqual(summary.inserted, 6)
            self.assertEqual(summary.skipped, 0)
            self.assertEqual(summary.conflicts, 0)
            self.assertEqual(summary.validation_errors, 0)

            rows = db.scalars(select(Employee).order_by(Employee.id)).all()
            self.assertEqual(len(rows), 6)

            expected = {r["id"]: r for r in load_mock_employees()}
            for row in rows:
                exp = expected[row.id]
                self.assertEqual(row.name_en, exp["name_en"])
                self.assertEqual(row.name_ar, exp["name_ar"])
                self.assertEqual(row.role, exp["role"])
                self.assertEqual(row.team, exp["team"])
                self.assertEqual(row.email, exp["email"])

    def test_second_seed_is_idempotent(self) -> None:
        with self.SessionLocal() as db:
            first = seed_employees(db=db)
            self.assertEqual(first.inserted, 6)

            second = seed_employees(db=db)
            self.assertEqual(second.inserted, 0)
            self.assertEqual(second.skipped, 6)
            self.assertEqual(second.conflicts, 0)
            self.assertEqual(second.validation_errors, 0)

            rows = db.scalars(select(Employee)).all()
            self.assertEqual(len(rows), 6)

    def test_conflicting_existing_record_is_not_overwritten_and_reported(self) -> None:
        with self.SessionLocal() as db:
            existing = Employee(
                id="EMP-01",
                name_en="Custom Name",
                name_ar="اسم مخصص",
                role="SENIOR_SUPPORT_AGENT",
                team="CUSTOMER_SUPPORT",
                email="custom.emp01@payflow.example",
            )
            db.add(existing)
            db.commit()

            summary = seed_employees(db=db)
            self.assertEqual(summary.inserted, 5)
            self.assertEqual(summary.skipped, 0)
            self.assertEqual(summary.conflicts, 1)
            self.assertEqual(summary.validation_errors, 0)

            emp01 = db.get(Employee, "EMP-01")
            self.assertIsNotNone(emp01)
            assert emp01 is not None
            self.assertEqual(emp01.name_en, "Custom Name")
            self.assertEqual(emp01.email, "custom.emp01@payflow.example")

    def test_cross_record_id_and_email_conflict_is_reported(self) -> None:
        with self.SessionLocal() as db:
            db.add(
                Employee(
                    id="EMP-01",
                    name_en="Other One",
                    name_ar="آخر",
                    role="SENIOR_SUPPORT_AGENT",
                    team="CUSTOMER_SUPPORT",
                    email="other1@payflow.example",
                )
            )
            db.add(
                Employee(
                    id="EMP-99",
                    name_en="Other Two",
                    name_ar="آخر ٢",
                    role="SUPPORT_AGENT",
                    team="CUSTOMER_SUPPORT",
                    email="sara.mansour@payflow.example",
                )
            )
            db.commit()

            summary = seed_employees(db=db)
            self.assertEqual(summary.inserted, 5)
            self.assertEqual(summary.skipped, 0)
            self.assertEqual(summary.conflicts, 1)
            self.assertEqual(summary.validation_errors, 0)

    def test_any_validation_error_aborts_entire_seed_atomically(self) -> None:
        mixed_records = [
            {
                "id": "EMP-10",
                "name_en": "Valid Employee",
                "name_ar": "موظف صالح",
                "role": "SUPPORT_AGENT",
                "team": "CUSTOMER_SUPPORT",
                "email": "valid@payflow.example",
            },
            {
                "id": "EMP-99",
                "name_en": "Invalid Role",
                "name_ar": "دور غير صالح",
                "role": "ADMIN",
                "team": "SECURITY",
                "email": "emp99@payflow.example",
            },
            {
                "id": "EMP-98",
                "name_en": "Invalid Team",
                "name_ar": "فريق غير صالح",
                "role": "SUPPORT_AGENT",
                "team": "FINANCE",
                "email": "emp98@payflow.example",
            },
            {
                "id": "EMP-97",
                "name_en": "",
                "name_ar": "اسم",
                "role": "SUPPORT_AGENT",
                "team": "CUSTOMER_SUPPORT",
                "email": "emp97@payflow.example",
            },
            {
                "id": "E" * 21,
                "name_en": "Too Long ID",
                "name_ar": "معرف طويل",
                "role": "SUPPORT_AGENT",
                "team": "CUSTOMER_SUPPORT",
                "email": "longid@payflow.example",
            },
        ]

        with self.SessionLocal() as db:
            summary = seed_employees(db=db, records=mixed_records)
            self.assertEqual(summary.inserted, 0)
            self.assertEqual(summary.skipped, 0)
            self.assertEqual(summary.conflicts, 0)
            self.assertEqual(summary.validation_errors, 4)

            rows = db.scalars(select(Employee)).all()
            self.assertEqual(len(rows), 0)

    def test_role_team_mismatch_and_disputes_are_rejected_atomically(self) -> None:
        mismatched_records = [
            {
                "id": "EMP-10",
                "name_en": "Valid Employee",
                "name_ar": "موظف صالح",
                "role": "SUPPORT_AGENT",
                "team": "CUSTOMER_SUPPORT",
                "email": "valid@payflow.example",
            },
            {
                "id": "EMP-20",
                "name_en": "Mismatched Team",
                "name_ar": "فريق غير متطابق",
                "role": "SECURITY_ANALYST",
                "team": "CUSTOMER_SUPPORT",
                "email": "mismatch@payflow.example",
            },
            {
                "id": "EMP-21",
                "name_en": "Disputes Unsupported",
                "name_ar": "نزاعات غير مدعومة",
                "role": "SUPPORT_AGENT",
                "team": "DISPUTES",
                "email": "disputes@payflow.example",
            },
        ]

        with self.SessionLocal() as db:
            summary = seed_employees(db=db, records=mismatched_records)
            self.assertEqual(summary.inserted, 0)
            self.assertEqual(summary.skipped, 0)
            self.assertEqual(summary.conflicts, 0)
            self.assertEqual(summary.validation_errors, 2)
            self.assertTrue(
                any("incompatible" in err for err in summary.errors)
            )
            self.assertTrue(
                any("DISPUTES" in err and "no supported roles" in err for err in summary.errors)
            )

            rows = db.scalars(select(Employee)).all()
            self.assertEqual(len(rows), 0)

    def test_duplicate_id_or_email_in_source_aborts_atomically(self) -> None:
        dup_records = [
            {
                "id": "EMP-10",
                "name_en": "First",
                "name_ar": "الأول",
                "role": "SUPPORT_AGENT",
                "team": "CUSTOMER_SUPPORT",
                "email": "dup@payflow.example",
            },
            {
                "id": "EMP-10",
                "name_en": "Second",
                "name_ar": "الثاني",
                "role": "SUPPORT_AGENT",
                "team": "CUSTOMER_SUPPORT",
                "email": "dup@payflow.example",
            },
        ]

        with self.SessionLocal() as db:
            summary = seed_employees(db=db, records=dup_records)
            self.assertEqual(summary.inserted, 0)
            self.assertEqual(summary.skipped, 0)
            self.assertEqual(summary.conflicts, 0)
            self.assertEqual(summary.validation_errors, 2)

            rows = db.scalars(select(Employee)).all()
            self.assertEqual(len(rows), 0)


if __name__ == "__main__":
    unittest.main()
