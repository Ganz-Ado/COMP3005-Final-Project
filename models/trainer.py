"""Trainer: a certified trainer who runs PT sessions and group classes."""
from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Identity, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base

if TYPE_CHECKING:
    from .group_class import GroupClass
    from .pt_session import PTSession
    from .trainer_availability import TrainerAvailability


class Trainer(Base):
    __tablename__ = "trainer"

    trainer_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    first_name: Mapped[str] = mapped_column(String(50))
    last_name: Mapped[str] = mapped_column(String(50))
    email: Mapped[str] = mapped_column(String(255), unique=True)
    phone: Mapped[str | None] = mapped_column(String(20))
    specialty: Mapped[str | None] = mapped_column(String(60))

    # DECLARES (1:N): each availability window belongs to exactly one trainer.
    availabilities: Mapped[list[TrainerAvailability]] = relationship(
        back_populates="trainer", cascade="all, delete-orphan"
    )
    # CONDUCTS (1:N) and TEACHES (1:N).
    pt_sessions: Mapped[list[PTSession]] = relationship(back_populates="trainer")
    group_classes: Mapped[list[GroupClass]] = relationship(back_populates="trainer")

    __table_args__ = (
        CheckConstraint("email = lower(email) AND position('@' in email) > 1", name="email_format"),
    )

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"

    def __repr__(self) -> str:
        return f"<Trainer {self.trainer_id} {self.email}>"
