"""PTSession: a personal training session (one member, one trainer, one room)."""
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
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base

if TYPE_CHECKING:
    from .member import Member
    from .room import Room
    from .trainer import Trainer

SESSION_STATUSES = ("SCHEDULED", "CANCELLED", "COMPLETED")


class PTSession(Base):
    __tablename__ = "pt_session"

    session_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    # All three foreign keys are NOT NULL: total participation of PTSession
    # in BOOKS, CONDUCTS and HOSTS (the system always assigns a room).
    member_id: Mapped[int] = mapped_column(ForeignKey("member.member_id"))
    trainer_id: Mapped[int] = mapped_column(ForeignKey("trainer.trainer_id"))
    room_id: Mapped[int] = mapped_column(ForeignKey("room.room_id"))
    start_time: Mapped[datetime] = mapped_column(DateTime)
    end_time: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(10), default="SCHEDULED", server_default="SCHEDULED")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    # Many-to-one sides use eager (joined) loading: every time a session is
    # shown, its member, trainer and room are needed, so one JOIN beats
    # three extra queries. innerjoin=True because the foreign keys are NOT NULL.
    member: Mapped[Member] = relationship(back_populates="pt_sessions", lazy="joined", innerjoin=True)
    trainer: Mapped[Trainer] = relationship(back_populates="pt_sessions", lazy="joined", innerjoin=True)
    room: Mapped[Room] = relationship(back_populates="pt_sessions", lazy="joined", innerjoin=True)

    __table_args__ = (
        CheckConstraint(f"status IN {SESSION_STATUSES}", name="status_values"),
        CheckConstraint("end_time > start_time", name="end_after_start"),
        CheckConstraint("CAST(start_time AS date) = CAST(end_time AS date)", name="same_day"),
        CheckConstraint(
            "end_time - start_time BETWEEN INTERVAL '30 minutes' AND INTERVAL '2 hours'",
            name="duration_range",
        ),
        # Conflict checks always filter by trainer (or room) and time.
        Index("ix_pt_session_trainer_start", "trainer_id", "start_time"),
        Index("ix_pt_session_room_start", "room_id", "start_time"),
        Index("ix_pt_session_member_start", "member_id", "start_time"),
    )

    @property
    def duration_minutes(self) -> int:
        return int((self.end_time - self.start_time).total_seconds() // 60)

    def __repr__(self) -> str:
        return f"<PTSession {self.session_id} {self.start_time:%Y-%m-%d %H:%M}>"
