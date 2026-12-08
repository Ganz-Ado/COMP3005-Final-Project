"""Room: a physical space (studio for classes, training room for PT)."""
from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Identity, Integer, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base

if TYPE_CHECKING:
    from .group_class import GroupClass
    from .pt_session import PTSession

ROOM_TYPES = ("STUDIO", "TRAINING")


class Room(Base):
    __tablename__ = "room"

    room_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True)
    room_type: Mapped[str] = mapped_column(String(10))
    capacity: Mapped[int] = mapped_column(SmallInteger)

    # HOSTS (1:N) and HELD_IN (1:N).
    pt_sessions: Mapped[list[PTSession]] = relationship(back_populates="room")
    group_classes: Mapped[list[GroupClass]] = relationship(back_populates="room")

    __table_args__ = (
        CheckConstraint(f"room_type IN {ROOM_TYPES}", name="room_type_values"),
        CheckConstraint("capacity > 0", name="capacity_positive"),
        # A training room must fit at least a trainer and a member.
        CheckConstraint("room_type <> 'TRAINING' OR capacity >= 2", name="training_fits_two"),
    )

    def __repr__(self) -> str:
        return f"<Room {self.room_id} {self.name}>"
