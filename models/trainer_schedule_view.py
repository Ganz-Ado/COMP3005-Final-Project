"""TrainerScheduleEntry: read-only ORM class mapped to the VIEW v_trainer_schedule.

The view (created in database_objects.py) merges PT sessions and group
classes into one list per trainer. Mapping it as a class lets the Schedule
View operation query it with the ORM like any other entity:

    select(TrainerScheduleEntry).where(TrainerScheduleEntry.trainer_id == 3)
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, event
from sqlalchemy.orm import Mapped, Session, mapped_column

from .base import ViewBase


class TrainerScheduleEntry(ViewBase):
    __tablename__ = "v_trainer_schedule"

    # A view has no primary key; (item_type, item_id) is unique within it,
    # which is all the ORM needs to track rows.
    item_type: Mapped[str] = mapped_column(String(5), primary_key=True)  # 'PT' or 'CLASS'
    item_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    trainer_id: Mapped[int] = mapped_column(Integer)
    start_time: Mapped[datetime] = mapped_column(DateTime)
    end_time: Mapped[datetime] = mapped_column(DateTime)
    room_name: Mapped[str] = mapped_column(String(50))
    title: Mapped[str] = mapped_column(String(150))
    participants: Mapped[int] = mapped_column(Integer)
    capacity: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10))

    def __repr__(self) -> str:
        return f"<TrainerScheduleEntry {self.item_type} {self.item_id}>"


@event.listens_for(Session, "before_flush")
def _reject_view_writes(session, flush_context, instances):
    """Views are read-only: refuse to INSERT/UPDATE/DELETE through the ORM."""
    for obj in (*session.new, *session.dirty, *session.deleted):
        if isinstance(obj, TrainerScheduleEntry):
            raise TypeError("v_trainer_schedule is a read-only view")
