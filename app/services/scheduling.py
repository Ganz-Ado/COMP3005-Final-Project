"""Shared scheduling rules used by member, trainer and admin operations.

All bookings are half-open intervals [start, end). Two intervals overlap
exactly when  existing.start < new.end  AND  new.start < existing.end.
Only SCHEDULED bookings block a time slot; cancelled ones do not.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.errors import BusinessRuleError
from models import Enrollment, GroupClass, PTSession, TrainerAvailability


def overlaps(start_col, end_col, start: datetime, end: datetime):
    """SQL condition: the row's [start_col, end_col) overlaps [start, end)."""
    return and_(start_col < end, end_col > start)


def validate_slot(
    start: datetime, minutes: int, *, min_minutes: int, max_minutes: int, now: datetime | None = None
) -> datetime:
    """Check a requested time slot and return its end time."""
    now = now or datetime.now()
    if start <= now:
        raise BusinessRuleError("The start time must be in the future.")
    if not min_minutes <= minutes <= max_minutes:
        raise BusinessRuleError(f"Duration must be between {min_minutes} and {max_minutes} minutes.")
    end = start + timedelta(minutes=minutes)
    if end.date() != start.date():
        raise BusinessRuleError("A booking must start and end on the same day.")
    return end


def _first(session: Session, stmt):
    return session.scalars(stmt.limit(1)).first()


def trainer_is_available(session: Session, trainer_id: int, start: datetime, end: datetime) -> bool:
    """True if one availability window fully contains [start, end)."""
    stmt = select(TrainerAvailability.availability_id).where(
        TrainerAvailability.trainer_id == trainer_id,
        TrainerAvailability.start_time <= start.time(),
        TrainerAvailability.end_time >= end.time(),
        or_(
            and_(TrainerAvailability.kind == "WEEKLY",
                 TrainerAvailability.day_of_week == start.isoweekday()),
            and_(TrainerAvailability.kind == "ONE_OFF",
                 TrainerAvailability.specific_date == start.date()),
        ),
    )
    return _first(session, stmt) is not None


def trainer_conflict(session, trainer_id, start, end, *, ignore_session=None, ignore_class=None) -> str | None:
    """Describe a clash with the trainer's other PT sessions or classes, if any."""
    pt = select(PTSession).where(
        PTSession.trainer_id == trainer_id,
        PTSession.status == "SCHEDULED",
        overlaps(PTSession.start_time, PTSession.end_time, start, end),
    )
    if ignore_session is not None:
        pt = pt.where(PTSession.session_id != ignore_session)
    if (hit := _first(session, pt)) is not None:
        return f"the trainer already has PT session #{hit.session_id} at {hit.start_time:%H:%M}"

    gc = select(GroupClass).where(
        GroupClass.trainer_id == trainer_id,
        GroupClass.status == "SCHEDULED",
        overlaps(GroupClass.start_time, GroupClass.end_time, start, end),
    )
    if ignore_class is not None:
        gc = gc.where(GroupClass.class_id != ignore_class)
    if (hit := _first(session, gc)) is not None:
        return f"the trainer is teaching '{hit.name}' at {hit.start_time:%H:%M}"
    return None


def room_conflict(session, room_id, start, end, *, ignore_session=None, ignore_class=None) -> str | None:
    """Describe a clash with another booking of the same room, if any."""
    pt = select(PTSession).where(
        PTSession.room_id == room_id,
        PTSession.status == "SCHEDULED",
        overlaps(PTSession.start_time, PTSession.end_time, start, end),
    )
    if ignore_session is not None:
        pt = pt.where(PTSession.session_id != ignore_session)
    if (hit := _first(session, pt)) is not None:
        return f"PT session #{hit.session_id} is in that room at {hit.start_time:%H:%M}"

    gc = select(GroupClass).where(
        GroupClass.room_id == room_id,
        GroupClass.status == "SCHEDULED",
        overlaps(GroupClass.start_time, GroupClass.end_time, start, end),
    )
    if ignore_class is not None:
        gc = gc.where(GroupClass.class_id != ignore_class)
    if (hit := _first(session, gc)) is not None:
        return f"class '{hit.name}' is in that room at {hit.start_time:%H:%M}"
    return None


def member_conflict(session, member_id, start, end, *, ignore_session=None, ignore_class=None) -> str | None:
    """Describe a clash with the member's own PT sessions or registered classes."""
    pt = select(PTSession).where(
        PTSession.member_id == member_id,
        PTSession.status == "SCHEDULED",
        overlaps(PTSession.start_time, PTSession.end_time, start, end),
    )
    if ignore_session is not None:
        pt = pt.where(PTSession.session_id != ignore_session)
    if (hit := _first(session, pt)) is not None:
        return f"the member already has PT session #{hit.session_id} at {hit.start_time:%H:%M}"

    gc = (
        select(GroupClass)
        .join(Enrollment, Enrollment.class_id == GroupClass.class_id)
        .where(
            Enrollment.member_id == member_id,
            GroupClass.status == "SCHEDULED",
            overlaps(GroupClass.start_time, GroupClass.end_time, start, end),
        )
    )
    if ignore_class is not None:
        gc = gc.where(GroupClass.class_id != ignore_class)
    if (hit := _first(session, gc)) is not None:
        return f"the member is registered for '{hit.name}' at {hit.start_time:%H:%M}"
    return None
