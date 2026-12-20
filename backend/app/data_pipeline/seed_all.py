from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.data_pipeline.generate_synthetic_data import generate_mvp_dataset
from app.data_pipeline.seed_complaints import ComplaintSeedSummary, seed_complaints
from app.data_pipeline.seed_customers import (
    SeedSummary as CustomerSeedSummary,
    load_mock_customers,
    seed_customers,
)
from app.data_pipeline.seed_employees import (
    SeedSummary as EmployeeSeedSummary,
    seed_employees,
)
from app.data_pipeline.seed_merchants import (
    SeedSummary as MerchantSeedSummary,
    seed_merchants,
)
from app.data_pipeline.seed_transactions import TxSeedSummary, seed_transactions
from app.database.base import Base
from app.database.connection import SessionLocal, engine
import app.models  # noqa: F401 - register all SQLAlchemy models on Base.metadata


@dataclass
class PipelineSummary:
    employees: EmployeeSeedSummary
    merchants: MerchantSeedSummary
    customers: CustomerSeedSummary
    transactions: TxSeedSummary
    complaints: ComplaintSeedSummary


def run_seed_pipeline(
    db: Session | None = None,
    include_showcase_customers: bool = False,
) -> PipelineSummary:
    """Run the full deterministic, idempotent PayFlow-AI seeding pipeline in FK order."""
    owns_session = db is None
    if owns_session:
        Base.metadata.create_all(bind=engine)
        session = SessionLocal()
    else:
        session = db

    try:
        emp_summary = seed_employees(db=session)
        merch_summary = seed_merchants(db=session)

        dataset = generate_mvp_dataset()
        customer_records: list[dict[str, Any]] = []
        if include_showcase_customers:
            customer_records.extend(load_mock_customers())
        customer_records.extend(dataset["customers"])

        cust_summary = seed_customers(db=session, records=customer_records)
        tx_summary = seed_transactions(
            transactions=dataset["transactions"],
            events=dataset["transaction_events"],
            db=session,
        )
        comp_summary = seed_complaints(
            complaints=dataset["complaints"],
            activities=dataset["complaint_activities"],
            db=session,
        )
    finally:
        if owns_session:
            session.close()

    print(
        f"Pipeline complete | "
        f"employees={emp_summary.inserted}ins/{emp_summary.skipped}skip/{emp_summary.conflicts}conf | "
        f"merchants={merch_summary.inserted}ins/{merch_summary.skipped}skip/{merch_summary.conflicts}conf | "
        f"customers={cust_summary.inserted}ins/{cust_summary.skipped}skip/{cust_summary.conflicts}conf | "
        f"transactions={tx_summary.transactions_inserted}ins/{tx_summary.transactions_skipped}skip | "
        f"events={tx_summary.events_inserted}ins/{tx_summary.events_skipped}skip | "
        f"complaints={comp_summary.complaints_inserted}ins/{comp_summary.complaints_skipped}skip | "
        f"activities={comp_summary.activities_inserted}ins/{comp_summary.activities_skipped}skip"
    )

    return PipelineSummary(
        employees=emp_summary,
        merchants=merch_summary,
        customers=cust_summary,
        transactions=tx_summary,
        complaints=comp_summary,
    )


if __name__ == "__main__":
    run_seed_pipeline()
