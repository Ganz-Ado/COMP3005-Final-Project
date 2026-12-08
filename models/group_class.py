"""GroupClass: a scheduled group fitness class."""
from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    SmallInteger,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base

if TYPE_CHECKING:
    from .admin import Admin
    from .enrollment import Enrollment
    from .member import Member
    from .room import Room
    from .trainer import Trainer

CLASS_STATUSES = ("SCHEDULED", "CANCELLED")


class GroupClass(Base):
    __tablename__ = "group_class"

    class_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    trainer_id: Mapped[int] = mapped_column(ForeignKey("trainer.trainer_id"))
    room_id: Mapped[int] = mapped_column(ForeignKey("room.room_id"))
    created_by_admin_id: Mapped[int] = mapped_column(ForeignKey("admin_staff.admin_id"))
    start_time: Mapped[datetime] = mapped_column(DateTime)
    end_time: Mapped[datetime] = mapped_column(DateTime)
    capacity: Mapped[int] = mapped_column(SmallInteger)
    status: Mapped[str] = mapped_column(String(10), default="SCHEDULED", server_default="SCHEDULED")

    # TEACHES and HELD_IN (N:1), eagerly loaded with an inner join (FKs are NOT NULL).
    trainer: Mapped[Trainer] = relationship(back_populates="group_classes", lazy="joined", innerjoin=True)
    room: Mapped[Room] = relationship(back_populates="group_classes", lazy="joined", innerjoin=True)
    # MANAGES (N:1): the admin who created the class.
    created_by: Mapped[Admin] = relationship(back_populates="classes_created")
    # ENROLLS_IN (M:N) through Enrollment; deleting a class deletes its registrations.
    enrollments: Mapped[list[Enrollment]] = relationship(
        back_populates="group_class", cascade="all, delete-orphan"
    )
    # M:N shortcut: the members registered in this class (read-only).
    members: Mapped[list[Member]] = relationship(secondary="enrollment", viewonly=True)

    __table_args__ = (
        CheckConstraint(f"status IN {CLASS_STATUSES}", name="status_values"),
        CheckConstraint("capacity > 0", name="capacity_positive"),
        CheckConstraint("end_time > start_time", name="end_after_start"),
        CheckConstraint("CAST(start_time AS date) = CAST(end_time AS date)", name="same_day"),
        CheckConstraint(
            "end_time - start_time BETWEEN INTERVAL '30 minutes' AND INTERVAL '3 hours'",
            name="duration_range",
        ),
        Index("ix_group_class_trainer_start", "trainer_id", "start_time"),
        Index("ix_group_class_room_start", "room_id", "start_time"),
    )

    @property
    def duration_minutes(self) -> int:
        return int((self.end_time - self.start_time).total_seconds() // 60)

    def __repr__(self) -> str:
        return f"<GroupClass {self.class_id} {self.name}>"
