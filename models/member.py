"""Member: a person registered with the club."""
from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Date, DateTime, Identity, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base

if TYPE_CHECKING:
    from .enrollment import Enrollment
    from .group_class import GroupClass
    from .health_metric import HealthMetric
    from .pt_session import PTSession

GENDERS = ("Male", "Female", "Other", "Prefer not to say")


class Member(Base):
    __tablename__ = "member"

    member_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    first_name: Mapped[str] = mapped_column(String(50))
    last_name: Mapped[str] = mapped_column(String(50))
    email: Mapped[str] = mapped_column(String(255), unique=True)
    date_of_birth: Mapped[date] = mapped_column(Date)
    gender: Mapped[str] = mapped_column(String(20))
    phone: Mapped[str | None] = mapped_column(String(20))
    registered_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    # LOGS (1:N): identifying relationship to the weak entity HealthMetric.
    # Lazy loading: the history is only fetched when it is accessed.
    health_metrics: Mapped[list[HealthMetric]] = relationship(
        back_populates="member",
        cascade="all, delete-orphan",
        order_by="HealthMetric.entry_no",
        lazy="select",
    )
    # BOOKS (1:N): a member books many PT sessions.
    pt_sessions: Mapped[list[PTSession]] = relationship(back_populates="member")
    # ENROLLS_IN (M:N), through the association object Enrollment.
    enrollments: Mapped[list[Enrollment]] = relationship(
        back_populates="member", cascade="all, delete-orphan"
    )
    # M:N shortcut through the enrollment table (read-only convenience).
    classes: Mapped[list[GroupClass]] = relationship(
        secondary="enrollment", viewonly=True, order_by="GroupClass.start_time"
    )

    __table_args__ = (
        CheckConstraint("email = lower(email) AND position('@' in email) > 1", name="email_format"),
        CheckConstraint(f"gender IN {GENDERS}", name="gender_values"),
        CheckConstraint(
            "length(trim(first_name)) > 0 AND length(trim(last_name)) > 0", name="names_not_blank"
        ),
    )

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"

    def __repr__(self) -> str:
        return f"<Member {self.member_id} {self.email}>"
