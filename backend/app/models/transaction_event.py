from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class TransactionEvent(Base):

    __tablename__ = "transaction_events"

    __table_args__ = (
        CheckConstraint(
            "source IN ('INTERNAL', 'PROVIDER', 'SYSTEM')",
            name="check_event_source",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(50),
        primary_key=True,
    )

    transaction_id: Mapped[str] = mapped_column(
        String(30),
        ForeignKey("transactions.id"),
        nullable=False,
        index=True,
    )

    event_time: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
    )

    code: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
    )

    source: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )