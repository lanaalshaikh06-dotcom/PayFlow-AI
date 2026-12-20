from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class Merchant(Base):
    __tablename__ = "merchants"

    id: Mapped[str] = mapped_column(
        String(20), primary_key=True
    )

    name: Mapped[str] = mapped_column(
        String(120), nullable=False
    )

    category_en: Mapped[str] = mapped_column(
        String(100), nullable=False
    )

    category_ar: Mapped[str] = mapped_column(
        String(100), nullable=False
    )