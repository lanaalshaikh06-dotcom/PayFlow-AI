from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class Complaint(Base):

    __tablename__ = "complaints"

    __table_args__ = (
        CheckConstraint(
            "category IN ("
            "'DELAYED_TRANSFER', "
            "'DUPLICATE_CHARGE', "
            "'UNAUTHORIZED_TRANSACTION', "
            "'FAILED_PAYMENT', "
            "'MISSING_REFUND', "
            "'INCORRECT_RECIPIENT', "
            "'UNEXPECTED_SUBSCRIPTION_CHARGE', "
            "'ACCOUNT_ACCESS', "
            "'UNEXPECTED_FEE', "
            "'OTHER'"
            ")",
            name="check_complaint_category",
        ),
        CheckConstraint(
            "status IN ("
            "'NEW', 'AWAITING_INFORMATION', "
            "'ASSIGNED', 'UNDER_INVESTIGATION', "
            "'RESOLVED', 'CLOSED'"
            ")",
            name="check_complaint_status",
        ),
        CheckConstraint(
            "priority IN ('P1_CRITICAL', 'P2_HIGH', 'P3_NORMAL')",
            name="check_complaint_priority",
        ),
        CheckConstraint(
            "original_language IN ('en', 'ar')",
            name="check_complaint_language",
        ),
        CheckConstraint(
            "channel IN ('PORTAL', 'ASSISTANT')",
            name="check_complaint_channel",
        ),
        CheckConstraint(
            "ai_review_status IN ('PENDING', 'ACCEPTED', 'OVERRIDDEN')",
            name="check_ai_review_status",
        ),
        CheckConstraint(
            "escalated_to IS NULL OR escalated_to IN "
            "('PAYMENT_OPERATIONS', 'SECURITY', 'DISPUTES')",
            name="check_escalation_team",
        ),
    )

    # Basic information
    id: Mapped[str] = mapped_column(
        String(30), primary_key=True
    )

    customer_id: Mapped[str] = mapped_column(
        String(20),
        ForeignKey("customers.id"),
        nullable=False,
        index=True,
    )

    category: Mapped[str] = mapped_column(
        String(40), nullable=False
    )

    description: Mapped[str] = mapped_column(
        Text, nullable=False
    )

    original_language: Mapped[str] = mapped_column(
        String(2), nullable=False
    )

    description_translation: Mapped[str | None] = mapped_column(
        Text, nullable=True
    )

    # Related transaction
    related_transaction_id: Mapped[str | None] = mapped_column(
        String(30),
        ForeignKey("transactions.id"),
        nullable=True,
        index=True,
    )

    # Complaint status
    status: Mapped[str] = mapped_column(
        String(30), nullable=False
    )

    priority: Mapped[str] = mapped_column(
        String(20), nullable=False
    )

    # Assignment
    assignee_id: Mapped[str | None] = mapped_column(
        String(20),
        ForeignKey("employees.id"),
        nullable=True,
        index=True,
    )

    escalated_to: Mapped[str | None] = mapped_column(
        String(30), nullable=True
    )

    channel: Mapped[str] = mapped_column(
        String(20), nullable=False
    )

    # Dates
    created_at: Mapped[str] = mapped_column(
        String(40), nullable=False
    )

    updated_at: Mapped[str] = mapped_column(
        String(40), nullable=False
    )

    resolved_at: Mapped[str | None] = mapped_column(
        String(40), nullable=True
    )

    resolution: Mapped[str | None] = mapped_column(
        Text, nullable=True
    )

    # AI Review
    ai_review_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="PENDING",
    )

    reviewed_by: Mapped[str | None] = mapped_column(
        String(20),
        ForeignKey("employees.id"),
        nullable=True,
    )

    reviewed_at: Mapped[str | None] = mapped_column(
        String(40), nullable=True
    )

    final_category: Mapped[str | None] = mapped_column(
        String(40), nullable=True
    )

    final_priority: Mapped[str | None] = mapped_column(
        String(20), nullable=True
    )