from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Numeric,
    String,
)

from app.database.base import Base
from sqlalchemy.orm import Mapped, mapped_column, relationship
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.models.customer import Customer


class Transaction(Base):
    __tablename__ = "transactions"

    __table_args__ = (
        CheckConstraint(
            "type IN ("
            "'WALLET_TRANSFER', "
            "'WALLET_TOPUP', "
            "'MERCHANT_PAYMENT', "
            "'SUBSCRIPTION_PAYMENT', "
            "'REFUND'"
            ")",
            name="check_transaction_type",
        ),
        CheckConstraint(
            "direction IN ('IN', 'OUT')",
            name="check_transaction_direction",
        ),
        CheckConstraint(
            "status IN ("
            "'CREATED', 'PENDING', 'PROCESSING', "
            "'COMPLETED', 'FAILED', 'CANCELLED', 'REVERSED'"
            ")",
            name="check_transaction_status",
        ),
        CheckConstraint(
            "amount >= 0 AND fee >= 0",
            name="check_transaction_amount",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(30), primary_key=True
    )

    customer_id: Mapped[str] = mapped_column(
        String(20),
        ForeignKey("customers.id"),
        nullable=False,
        index=True,
    )

    transaction_type: Mapped[str] = mapped_column(
        "type", String(30), nullable=False
    )

    direction: Mapped[str] = mapped_column(
        String(3), nullable=False
    )

    amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )

    fee: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00"),
    )

    currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default="USD"
    )

    status: Mapped[str] = mapped_column(
        String(20), nullable=False
    )

    created_at: Mapped[str] = mapped_column(
        String(40), nullable=False
    )

    updated_at: Mapped[str] = mapped_column(
        String(40), nullable=False
    )

    merchant_id: Mapped[str | None] = mapped_column(
        String(20),
        ForeignKey("merchants.id"),
        nullable=True,
        index=True,
    )

    reference: Mapped[str] = mapped_column(
        String(100), unique=True, nullable=False
    )

    provider_reference: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )

    provider_status: Mapped[str | None] = mapped_column(
        String(20), nullable=True
    )

    refund_status: Mapped[str | None] = mapped_column(
        String(20), nullable=True
    )

    related_transaction_id: Mapped[str | None] = mapped_column(
        String(30),
        ForeignKey("transactions.id"),
        nullable=True,
        index=True,
    )

    sender_name_en: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )

    sender_name_ar: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )

    sender_identifier: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )

    recipient_name_en: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )

    recipient_name_ar: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )

    recipient_identifier: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )
    customer: Mapped["Customer"] = relationship(
    back_populates="transactions"
)