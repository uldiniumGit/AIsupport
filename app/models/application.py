from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Application(Base):
    __tablename__ = "applications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    industry: Mapped[str] = mapped_column(String(500), nullable=False)
    problem: Mapped[str] = mapped_column(Text, nullable=False)
    consultation_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    telegram_contact: Mapped[str | None] = mapped_column(String(200), nullable=True)
    consultation_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        CheckConstraint("consultation_status IN ('pending', 'confirmed')", name="ck_applications_consultation_status"),
        Index(
            "uq_applications_consultation_slot",
            "consultation_at",
            unique=True,
            postgresql_where=text("consultation_at IS NOT NULL"),
        ),
    )
