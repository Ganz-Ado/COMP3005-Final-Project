"""Enrollment: maps the M:N relationship ENROLLS_IN (Member <-> GroupClass).

In the ER model, ENROLLS_IN is a many-to-many relationship with one attribute
of its own, enrolled_at. A many-to-many relationship becomes its own table
whose primary key combines both foreign keys; in SQLAlchemy that table is
mapped as an "association object" so enrolled_at can be read and written.
The composite primary key (member_id, class_id) makes a duplicate
registration impossible.
"""
from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Index, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base

if TYPE_CHECKING:
    from .group_class import GroupClass
    from .member import Member


class Enrollment(Base):
    __tablename__ = "enrollment"

    member_id: Mapped[int] = mapped_column(
        ForeignKey("member.member_id", ondelete="CASCADE"), primary_key=True
    )
    class_id: Mapped[int] = mapped_column(
        ForeignKey("group_class.class_id", ondelete="CASCADE"), primary_key=True
    )
    enrolled_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    member: Mapped[Member] = relationship(back_populates="enrollments")
    group_class: Mapped[GroupClass] = relationship(back_populates="enrollments")

    __table_args__ = (
        # THE INDEX highlighted in the report. The primary-key index is sorted
        # by (member_id, class_id), so it cannot efficiently answer
        # "WHERE class_id = ?" (class_id is not its leading column). Capacity
        # checks and the schedule view count registrations per class, so they
        # need an index that starts with class_id.
        Index("ix_enrollment_class_id", "class_id"),
    )

    def __repr__(self) -> str:
        return f"<Enrollment member={self.member_id} class={self.class_id}>"
