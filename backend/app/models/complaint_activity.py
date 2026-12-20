from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class ComplaintActivity(Base):
    __tablename__ = "complaint_activities"

    __table_args__ = (
        CheckConstraint(
            "actor_kind IN ('CUSTOMER', 'EMPLOYEE', 'SYSTEM')",
            name="check_activity_actor",
        ),
        CheckConstraint(
            "visibility IN ('INTERNAL', 'CUSTOMER')",
            name="check_activity_visibility",
        ),
        CheckConstraint(
            "type IN ("
            "'CREATED', 'STATUS_CHANGED', 'ASSIGNED', "
            "'NOTE', 'INFO_REQUESTED', 'CUSTOMER_REPLY', "
            "'ESCALATED', 'RESOLVED', 'AI_REVIEWED'"
            ")",
            name="check_activity_type",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(50),
        primary_key=True,
    )

    complaint_id: Mapped[str] = mapped_column(
        String(30),
        ForeignKey("complaints.id"),
        nullable=False,
        index=True,
    )

    occurred_at: Mapped[str] = mapped_column(
        "at",
        String(40),
        nullable=False,
    )

    activity_type: Mapped[str] = mapped_column(
        "type",
        String(30),
        nullable=False,
    )

    actor_kind: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    actor_id: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
    )

    visibility: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    from_status: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
    )

    to_status: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
    )

    assignee_id: Mapped[str | None] = mapped_column(
        String(20),
        ForeignKey("employees.id"),
        nullable=True,
    )

    team: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
    )

    category: Mapped[str | None] = mapped_column(
        String(40),
        nullable=True,
    )

    priority: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
    )