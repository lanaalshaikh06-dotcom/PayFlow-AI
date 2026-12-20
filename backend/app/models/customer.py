from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.transaction import Transaction

class Customer(Base):
    

    __tablename__ = "customers"

    __table_args__ = (
        CheckConstraint(
            "preferred_language IN ('en', 'ar')",
            name="check_customer_language",
        ),
    )

    # Primary Key
    id: Mapped[str] = mapped_column(
        String(20),
        primary_key=True,
    )

    # Bilingual name
    name_en: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    name_ar: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    # Contact information
    email: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        nullable=False,
        index=True,
    )

    phone: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    # Wallet information
    wallet_id: Mapped[str] = mapped_column(
        String(30),
        unique=True,
        nullable=False,
        index=True,
    )

    balance: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00"),
    )

    # KYC
    kyc_verified: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )

    # Registration information
    joined_at: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
    )

    city_en: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    city_ar: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    preferred_language: Mapped[str] = mapped_column(
        String(2),
        nullable=False,
    )
    transactions: Mapped[list["Transaction"]] = relationship(
    back_populates="customer"
    )