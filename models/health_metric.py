"""HealthMetric: one time-stamped health measurement entry for a member.

Weak entity. It has no key of its own: an entry is identified by its owner
(member_id) plus the partial key entry_no, which is numbered 1, 2, 3, ...
separately for each member. New entries are always inserted, never updated,
so the full history is kept.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, Numeric, SmallInteger
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base

if TYPE_CHECKING:
    from .member import Member


class HealthMetric(Base):
    __tablename__ = "health_metric"

    # Composite primary key = owner's key + partial key.
    member_id: Mapped[int] = mapped_column(
        ForeignKey("member.member_id", ondelete="CASCADE"), primary_key=True
    )
    entry_no: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)

    recorded_at: Mapped[datetime] = mapped_column(DateTime)
    weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    height_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    heart_rate_bpm: Mapped[int | None] = mapped_column(SmallInteger)
    body_fat_pct: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))

    # N:1 back to the owner (identifying relationship, total participation).
    member: Mapped[Member] = relationship(back_populates="health_metrics")

    __table_args__ = (
        CheckConstraint("entry_no > 0", name="entry_no_positive"),
        CheckConstraint("weight_kg IS NULL OR weight_kg BETWEEN 20 AND 400", name="weight_range"),
        CheckConstraint("height_cm IS NULL OR height_cm BETWEEN 50 AND 260", name="height_range"),
        CheckConstraint(
            "heart_rate_bpm IS NULL OR heart_rate_bpm BETWEEN 25 AND 250", name="heart_rate_range"
        ),
        CheckConstraint(
            "body_fat_pct IS NULL OR body_fat_pct BETWEEN 2 AND 75", name="body_fat_range"
        ),
        CheckConstraint(
            "num_nonnulls(weight_kg, height_cm, heart_rate_bpm, body_fat_pct) >= 1",
            name="at_least_one_value",
        ),
    )

    def __repr__(self) -> str:
        return f"<HealthMetric member={self.member_id} entry={self.entry_no}>"
