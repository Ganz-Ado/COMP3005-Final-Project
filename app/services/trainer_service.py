"""Trainer operations.

  5. Set Availability  add_availability, update_availability, remove_availability
  6. Schedule View     trainer_schedule (reads the v_trainer_schedule VIEW)
"""
from __future__ import annotations

from datetime import date, datetime, time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import BusinessRuleError, unit_of_work
from app.services.scheduling import trainer_is_available
from models import (
    AVAILABILITY_KINDS,
    GroupClass,
    PTSession,
    Trainer,
    TrainerAvailability,
    TrainerScheduleEntry,
)


def find_trainer_by_email(session: Session, email: str) -> Trainer | None:
    return session.scalar(select(Trainer).where(Trainer.email == email.strip().lower()))


# --------------------------------------------------------------------------
# 5. Set Availability
# --------------------------------------------------------------------------
def _check_times(start_time: time, end_time: time) -> None:
    if start_time >= end_time:
        raise BusinessRuleError("The start time must be before the end time.")


def _ensure_commitments_still_covered(session: Session, trainer_id: int, now: datetime) -> None:
    """After a change, every upcoming booking must still sit inside a window."""
    uncovered: list[str] = []
    sessions = session.scalars(
        select(PTSession).where(PTSession.trainer_id == trainer_id,
                                PTSession.status == "SCHEDULED", PTSession.start_time > now)
    )
    for pt in sessions:
        if not trainer_is_available(session, trainer_id, pt.start_time, pt.end_time):
            uncovered.append(f"PT session #{pt.session_id} on {pt.start_time:%a %Y-%m-%d %H:%M}")
    classes = session.scalars(
        select(GroupClass).where(GroupClass.trainer_id == trainer_id,
                                 GroupClass.status == "SCHEDULED", GroupClass.start_time > now)
    )
    for gc in classes:
        if not trainer_is_available(session, trainer_id, gc.start_time, gc.end_time):
            uncovered.append(f"class '{gc.name}' on {gc.start_time:%a %Y-%m-%d %H:%M}")
    if uncovered:
        raise BusinessRuleError(
            "This change would leave booked commitments outside your availability: "
            + "; ".join(uncovered)
        )


@unit_of_work
def add_availability(
    session: Session,
    trainer_id: int,
    *,
    kind: str,
    start_time: time,
    end_time: time,
    day_of_week: int | None = None,
    specific_date: date | None = None,
    today: date | None = None,
) -> TrainerAvailability:
    kind = kind.upper()
    if kind not in AVAILABILITY_KINDS:
        raise BusinessRuleError(f"Kind must be one of {', '.join(AVAILABILITY_KINDS)}.")
    _check_times(start_time, end_time)
    if kind == "WEEKLY":
        if day_of_week is None or not 1 <= day_of_week <= 7:
            raise BusinessRuleError("Weekly windows need a day of week from 1 (Mon) to 7 (Sun).")
        specific_date = None
    else:
        if specific_date is None:
            raise BusinessRuleError("One-off windows need a date.")
        if specific_date < (today or date.today()):
            raise BusinessRuleError("A one-off window cannot be in the past.")
        day_of_week = None

    trainer = session.get(Trainer, trainer_id)
    if trainer is None:
        raise BusinessRuleError("Trainer not found.")

    window = TrainerAvailability(kind=kind, day_of_week=day_of_week, specific_date=specific_date,
                                 start_time=start_time, end_time=end_time)
    trainer.availabilities.append(window)
    session.flush()  # trg_availability_no_overlap runs here and may reject the row
    return window


def _own_window(session: Session, trainer_id: int, availability_id: int) -> TrainerAvailability:
    window = session.get(TrainerAvailability, availability_id)
    if window is None or window.trainer_id != trainer_id:
        raise BusinessRuleError("Availability window not found for this trainer.")
    return window


@unit_of_work
def update_availability(
    session: Session,
    trainer_id: int,
    availability_id: int,
    *,
    start_time: time,
    end_time: time,
    now: datetime | None = None,
) -> TrainerAvailability:
    _check_times(start_time, end_time)
    window = _own_window(session, trainer_id, availability_id)
    window.start_time, window.end_time = start_time, end_time
    session.flush()  # trigger re-checks overlap on UPDATE
    _ensure_commitments_still_covered(session, trainer_id, now or datetime.now())
    return window


@unit_of_work
def remove_availability(
    session: Session, trainer_id: int, availability_id: int, *, now: datetime | None = None
) -> None:
    window = _own_window(session, trainer_id, availability_id)
    session.delete(window)
    session.flush()
    _ensure_commitments_still_covered(session, trainer_id, now or datetime.now())


def list_availability(session: Session, trainer_id: int) -> list[TrainerAvailability]:
    stmt = (
        select(TrainerAvailability)
        .where(TrainerAvailability.trainer_id == trainer_id)
        .order_by(TrainerAvailability.kind.desc(), TrainerAvailability.day_of_week,
                  TrainerAvailability.specific_date, TrainerAvailability.start_time)
    )
    return list(session.scalars(stmt))


# --------------------------------------------------------------------------
# 6. Schedule View
# --------------------------------------------------------------------------
def trainer_schedule(
    session: Session,
    trainer_id: int,
    *,
    now: datetime | None = None,
    include_cancelled: bool = False,
) -> list[TrainerScheduleEntry]:
    """Upcoming PT sessions and classes for one trainer, from the VIEW."""
    stmt = (
        select(TrainerScheduleEntry)
        .where(TrainerScheduleEntry.trainer_id == trainer_id,
               TrainerScheduleEntry.end_time > (now or datetime.now()))
        .order_by(TrainerScheduleEntry.start_time)
        # View rows have no change tracking: always overwrite cached copies.
        .execution_options(populate_existing=True)
    )
    if not include_cancelled:
        stmt = stmt.where(TrainerScheduleEntry.status == "SCHEDULED")
    return list(session.scalars(stmt))
