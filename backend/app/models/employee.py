from sqlalchemy import CheckConstraint, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class Employee(Base):
    __tablename__ = "employees"

    __table_args__ = (
        CheckConstraint(
            "role IN ("
            "'SUPPORT_AGENT', "
            "'SENIOR_SUPPORT_AGENT', "
            "'PAYMENT_OPS_ANALYST', "
            "'PAYMENT_OPS_LEAD', "
            "'SECURITY_ANALYST', "
            "'SUPPORT_SUPERVISOR'"
            ")",
            name="check_employee_role",
        ),
        CheckConstraint(
            "team IN ("
            "'CUSTOMER_SUPPORT', "
            "'PAYMENT_OPERATIONS', "
            "'SECURITY', "
            "'DISPUTES'"
            ")",
            name="check_employee_team",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(20),
        primary_key=True,
    )

    name_en: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    name_ar: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    role: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
    )

    team: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
    )

    email: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        index=True,
        nullable=False,
    )
