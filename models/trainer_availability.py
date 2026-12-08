"""TrainerAvailability: one window of time when a trainer can work.

Two kinds of window share one entity:
  * WEEKLY  - repeats every week on day_of_week (ISO: 1 = Monday ... 7 = Sunday)
  * ONE_OFF - a single date (specific_date)

The CHECK constraint ``kind_shape`` guarantees each row fills exactly the
columns its kind needs. Overlapping windows for the same trainer are rejected
by the trigger ``trg_availability_no_overlap`` (see database_objects.py),
because an overlap compares ranges across rows, which UNIQUE cannot do.
"""
from __future__ import annotations

from datetime import date, time
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    Identity,
    Index,
    Integer,
    SmallInteger,
    String,
    Time,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base

if TYPE_CHECKING:
    from .trainer import Trainer

AVAILABILITY_KINDS = ("WEEKLY", "ONE_OFF")
DAY_NAMES = {1: "Monday", 2: "Tuesday", 3: "Wednesday", 4: "Thursday",
             5: "Friday", 6: "Saturday", 7: "Sunday"}


class TrainerAvailability(Base):
    __tablename__ = "trainer_availability"

    availability_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    trainer_id: Mapped[int] = mapped_column(
        ForeignKey("trainer.trainer_id", ondelete="CASCADE")
    )
    kind: Mapped[str] = mapped_column(String(10))
    day_of_week: Mapped[int | None] = mapped_column(SmallInteger)
    specific_date: Mapped[date | None] = mapped_column(Date)
    start_time: Mapped[time] = mapped_column(Time)
    end_time: Mapped[time] = mapped_column(Time)

    trainer: Mapped[Trainer] = relationship(back_populates="availabilities")

    __table_args__ = (
        CheckConstraint(f"kind IN {AVAILABILITY_KINDS}", name="kind_values"),
        CheckConstraint("start_time < end_time", name="start_before_end"),
        CheckConstraint(
            "(kind = 'WEEKLY' AND day_of_week BETWEEN 1 AND 7 AND specific_date IS NULL)"
            " OR (kind = 'ONE_OFF' AND specific_date IS NOT NULL AND day_of_week IS NULL)",
            name="kind_shape",
        ),
        Index("ix_trainer_availability_trainer", "trainer_id"),
    )

    def describe(self) -> str:
        span = f"{self.start_time:%H:%M}-{self.end_time:%H:%M}"
        if self.kind == "WEEKLY":
            return f"Every {DAY_NAMES[self.day_of_week]} {span}"
        return f"{self.specific_date:%a %Y-%m-%d} {span} (one-off)"

    def __repr__(self) -> str:
        return f"<TrainerAvailability {self.availability_id} {self.describe()}>"
