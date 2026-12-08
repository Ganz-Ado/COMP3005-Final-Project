"""Member operations.

  1. User Registration         register_member
  2. Health History            log_health_metric, health_history
  3. PT Session Scheduling     book_pt_session, reschedule_pt_session, cancel_pt_session
  4. Group Class Registration  register_for_class
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import BusinessRuleError, unit_of_work
from app.services.scheduling import (
    member_conflict,
    room_conflict,
    trainer_conflict,
    trainer_is_available,
    validate_slot,
)
from models import GENDERS, Enrollment, GroupClass, HealthMetric, Member, PTSession, Room, Trainer

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_AGE = 16
PT_MIN_MINUTES, PT_MAX_MINUTES = 30, 120
# An entry identical to one logged this recently is treated as an accidental resubmission.
DUPLICATE_WINDOW = timedelta(minutes=10)

# Accepted ranges for each metric: (label, low, high).
METRIC_RANGES = {
    "weight_kg": ("Weight (kg)", Decimal("20"), Decimal("400")),
    "height_cm": ("Height (cm)", Decimal("50"), Decimal("260")),
    "heart_rate_bpm": ("Heart rate (bpm)", Decimal("25"), Decimal("250")),
    "body_fat_pct": ("Body fat (%)", Decimal("2"), Decimal("75")),
}


# --------------------------------------------------------------------------
# 1. User Registration
# --------------------------------------------------------------------------
def _age(born: date, today: date) -> int:
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


@unit_of_work
def register_member(
    session: Session,
    *,
    first_name: str,
    last_name: str,
    email: str,
    date_of_birth: date,
    gender: str,
    phone: str | None = None,
    today: date | None = None,
) -> Member:
    first_name, last_name = first_name.strip(), last_name.strip()
    email = email.strip().lower()
    today = today or date.today()

    if not first_name or not last_name:
        raise BusinessRuleError("First and last name are required.")
    if not EMAIL_RE.match(email):
        raise BusinessRuleError(f"'{email}' is not a valid email address.")
    if gender not in GENDERS:
        raise BusinessRuleError(f"Gender must be one of: {', '.join(GENDERS)}.")
    if date_of_birth > today:
        raise BusinessRuleError("Date of birth cannot be in the future.")
    if _age(date_of_birth, today) < MIN_AGE:
        raise BusinessRuleError(f"Members must be at least {MIN_AGE} years old.")

    # Unique email (the UNIQUE constraint is the backstop if two people race).
    if session.scalar(select(Member.member_id).where(Member.email == email)) is not None:
        raise BusinessRuleError(f"The email {email} is already registered.")

    member = Member(
        first_name=first_name,
        last_name=last_name,
        email=email,
        date_of_birth=date_of_birth,
        gender=gender,
        phone=(phone or "").strip() or None,
    )
    session.add(member)
    session.flush()  # INSERT ... RETURNING member_id
    return member


def find_member_by_email(session: Session, email: str) -> Member | None:
    return session.scalar(select(Member).where(Member.email == email.strip().lower()))


# --------------------------------------------------------------------------
# 2. Health History (append-only, time-stamped)
# --------------------------------------------------------------------------
def _to_decimal(name: str, value) -> Decimal | None:
    if value is None or value == "":
        return None
    label, low, high = METRIC_RANGES[name]
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise BusinessRuleError(f"{label} must be a number.") from None
    if not low <= number <= high:
        raise BusinessRuleError(f"{label} must be between {low} and {high}.")
    return number


@unit_of_work
def log_health_metric(
    session: Session,
    member_id: int,
    *,
    weight_kg=None,
    height_cm=None,
    heart_rate_bpm=None,
    body_fat_pct=None,
    recorded_at: datetime | None = None,
) -> HealthMetric:
    values = {
        "weight_kg": _to_decimal("weight_kg", weight_kg),
        "height_cm": _to_decimal("height_cm", height_cm),
        "heart_rate_bpm": _to_decimal("heart_rate_bpm", heart_rate_bpm),
        "body_fat_pct": _to_decimal("body_fat_pct", body_fat_pct),
    }
    if all(v is None for v in values.values()):
        raise BusinessRuleError("Enter at least one health metric.")
    if values["heart_rate_bpm"] is not None:
        if values["heart_rate_bpm"] != values["heart_rate_bpm"].to_integral_value():
            raise BusinessRuleError("Heart rate must be a whole number.")
        values["heart_rate_bpm"] = int(values["heart_rate_bpm"])

    recorded_at = recorded_at or datetime.now().replace(microsecond=0)
    if recorded_at > datetime.now():
        raise BusinessRuleError("A measurement cannot be recorded in the future.")

    # Lock the owner row so two simultaneous entries cannot get the same entry_no.
    member = session.get(Member, member_id, with_for_update=True)
    if member is None:
        raise BusinessRuleError("Member not found.")

    # Reject an accidental double submission: same values as an entry logged
    # within DUPLICATE_WINDOW of this one.
    duplicate = session.scalar(
        select(HealthMetric.entry_no).where(
            HealthMetric.member_id == member_id,
            HealthMetric.recorded_at.between(recorded_at - DUPLICATE_WINDOW,
                                             recorded_at + DUPLICATE_WINDOW),
            *[(getattr(HealthMetric, k).is_(None) if v is None else getattr(HealthMetric, k) == v)
              for k, v in values.items()],
        ).limit(1)
    )
    if duplicate is not None:
        raise BusinessRuleError(
            f"This matches entry #{duplicate}, logged within the last "
            f"{int(DUPLICATE_WINDOW.total_seconds() // 60)} minutes; it was not saved twice."
        )

    # Partial key of the weak entity: next number within this member's history.
    next_no = session.scalar(
        select(func.coalesce(func.max(HealthMetric.entry_no), 0) + 1)
        .where(HealthMetric.member_id == member_id)
    )
    metric = HealthMetric(entry_no=next_no, recorded_at=recorded_at, **values)
    member.health_metrics.append(metric)  # one-to-many: the ORM fills member_id
    session.flush()
    return metric


def health_history(session: Session, member_id: int) -> list[HealthMetric]:
    stmt = (
        select(HealthMetric)
        .where(HealthMetric.member_id == member_id)
        .order_by(HealthMetric.entry_no)
    )
    return list(session.scalars(stmt))


# --------------------------------------------------------------------------
# 3. PT Session Scheduling (book, reschedule, cancel)
# --------------------------------------------------------------------------
def _check_pt_slot(session, member_id, trainer: Trainer, start, end, ignore_session=None) -> None:
    if not trainer_is_available(session, trainer.trainer_id, start, end):
        raise BusinessRuleError(
            f"{trainer.full_name} is not available {start:%a %Y-%m-%d} "
            f"{start:%H:%M}-{end:%H:%M}."
        )
    if clash := trainer_conflict(session, trainer.trainer_id, start, end, ignore_session=ignore_session):
        raise BusinessRuleError(f"Trainer conflict: {clash}.")
    if clash := member_conflict(session, member_id, start, end, ignore_session=ignore_session):
        raise BusinessRuleError(f"Member conflict: {clash}.")


def _pick_training_room(session, start, end, *, ignore_session=None, prefer_room_id=None) -> Room:
    """System room assignment: the smallest free training room."""
    rooms = list(
        session.scalars(
            select(Room)
            .where(Room.room_type == "TRAINING")
            .order_by(Room.capacity, Room.room_id)
            .with_for_update()  # lock candidates so two bookings cannot grab the same room
        )
    )
    if prefer_room_id is not None:  # on reschedule, keep the current room if possible
        rooms.sort(key=lambda r: r.room_id != prefer_room_id)
    for room in rooms:
        if room_conflict(session, room.room_id, start, end, ignore_session=ignore_session) is None:
            return room
    raise BusinessRuleError(f"No training room is free {start:%a %Y-%m-%d %H:%M}-{end:%H:%M}.")


@unit_of_work
def book_pt_session(
    session: Session,
    member_id: int,
    trainer_id: int,
    start: datetime,
    duration_minutes: int = 60,
    *,
    now: datetime | None = None,
) -> PTSession:
    end = validate_slot(start, duration_minutes, min_minutes=PT_MIN_MINUTES,
                        max_minutes=PT_MAX_MINUTES, now=now)
    member = session.get(Member, member_id, with_for_update=True)
    if member is None:
        raise BusinessRuleError("Member not found.")
    trainer = session.get(Trainer, trainer_id, with_for_update=True)
    if trainer is None:
        raise BusinessRuleError("Trainer not found.")

    _check_pt_slot(session, member_id, trainer, start, end)
    room = _pick_training_room(session, start, end)

    pt = PTSession(member=member, trainer=trainer, room=room, start_time=start, end_time=end)
    session.add(pt)
    session.flush()
    return pt


@unit_of_work
def reschedule_pt_session(
    session: Session,
    member_id: int,
    session_id: int,
    new_start: datetime,
    duration_minutes: int | None = None,
    *,
    now: datetime | None = None,
) -> PTSession:
    now = now or datetime.now()
    # Same lock order as book_pt_session (member, then trainer, then rooms), so
    # concurrent bookings by one member are serialised and cannot overlap.
    if session.get(Member, member_id, with_for_update=True) is None:
        raise BusinessRuleError("Member not found.")
    pt = session.get(PTSession, session_id, with_for_update={"of": PTSession})
    if pt is None or pt.member_id != member_id:
        raise BusinessRuleError("PT session not found for this member.")
    if pt.status != "SCHEDULED":
        raise BusinessRuleError(f"Only scheduled sessions can be rescheduled (this one is {pt.status}).")
    if pt.start_time <= now:
        raise BusinessRuleError("A session that has already started cannot be rescheduled.")

    minutes = duration_minutes or pt.duration_minutes
    end = validate_slot(new_start, minutes, min_minutes=PT_MIN_MINUTES,
                        max_minutes=PT_MAX_MINUTES, now=now)
    session.get(Trainer, pt.trainer_id, with_for_update=True)

    # Exclude the session itself so it does not conflict with its old slot.
    _check_pt_slot(session, member_id, pt.trainer, new_start, end, ignore_session=pt.session_id)
    room = _pick_training_room(session, new_start, end, ignore_session=pt.session_id,
                               prefer_room_id=pt.room_id)

    pt.start_time, pt.end_time, pt.room = new_start, end, room
    session.flush()
    return pt


@unit_of_work
def cancel_pt_session(session: Session, member_id: int, session_id: int, *, now: datetime | None = None) -> PTSession:
    now = now or datetime.now()
    pt = session.get(PTSession, session_id, with_for_update={"of": PTSession})
    if pt is None or pt.member_id != member_id:
        raise BusinessRuleError("PT session not found for this member.")
    if pt.status != "SCHEDULED":
        raise BusinessRuleError(f"This session is already {pt.status}.")
    if pt.start_time <= now:
        raise BusinessRuleError("A session that has already started cannot be cancelled.")
    pt.status = "CANCELLED"
    session.flush()
    return pt


def upcoming_pt_sessions(session: Session, member_id: int, *, now: datetime | None = None) -> list[PTSession]:
    stmt = (
        select(PTSession)
        .where(PTSession.member_id == member_id, PTSession.status == "SCHEDULED",
               PTSession.start_time > (now or datetime.now()))
        .order_by(PTSession.start_time)
    )
    return list(session.scalars(stmt))


def list_trainers(session: Session) -> list[Trainer]:
    return list(session.scalars(select(Trainer).order_by(Trainer.trainer_id)))


# --------------------------------------------------------------------------
# 4. Group Class Registration
# --------------------------------------------------------------------------
def _enrolled_count(session: Session, class_id: int) -> int:
    # Served by ix_enrollment_class_id.
    return session.scalar(
        select(func.count()).select_from(Enrollment).where(Enrollment.class_id == class_id)
    )


@unit_of_work
def register_for_class(session: Session, member_id: int, class_id: int, *, now: datetime | None = None) -> Enrollment:
    now = now or datetime.now()
    # Lock the member row first (as PT booking does) so this registration and a
    # PT booking by the same member cannot run at once and overlap.
    member = session.get(Member, member_id, with_for_update=True)
    if member is None:
        raise BusinessRuleError("Member not found.")
    # Lock the class row: capacity is checked and used in the same transaction.
    group_class = session.get(GroupClass, class_id, with_for_update={"of": GroupClass})
    if group_class is None:
        raise BusinessRuleError("Class not found.")
    if group_class.status != "SCHEDULED":
        raise BusinessRuleError(f"'{group_class.name}' has been cancelled.")
    if group_class.start_time <= now:
        raise BusinessRuleError(f"'{group_class.name}' has already started.")
    if session.get(Enrollment, (member_id, class_id)) is not None:
        raise BusinessRuleError(f"You are already registered for '{group_class.name}'.")

    taken = _enrolled_count(session, class_id)
    if taken >= group_class.capacity:
        raise BusinessRuleError(f"'{group_class.name}' is full ({taken}/{group_class.capacity}).")
    if clash := member_conflict(session, member_id, group_class.start_time, group_class.end_time):
        raise BusinessRuleError(f"Time conflict: {clash}.")

    enrollment = Enrollment(member=member, group_class=group_class)
    session.add(enrollment)
    session.flush()  # trg_enrollment_capacity re-checks capacity inside PostgreSQL
    return enrollment


def open_classes(session: Session, *, now: datetime | None = None) -> list[tuple[GroupClass, int]]:
    """Upcoming scheduled classes with their current registration counts."""
    counts = (
        select(Enrollment.class_id, func.count().label("taken"))
        .group_by(Enrollment.class_id)
        .subquery()
    )
    stmt = (
        select(GroupClass, func.coalesce(counts.c.taken, 0))
        .outerjoin(counts, counts.c.class_id == GroupClass.class_id)
        .where(GroupClass.status == "SCHEDULED", GroupClass.start_time > (now or datetime.now()))
        .order_by(GroupClass.start_time)
    )
    return [(gc, taken) for gc, taken in session.execute(stmt)]


def my_classes(session: Session, member_id: int, *, now: datetime | None = None) -> list[GroupClass]:
    stmt = (
        select(GroupClass)
        .join(Enrollment, Enrollment.class_id == GroupClass.class_id)
        .where(Enrollment.member_id == member_id, GroupClass.status == "SCHEDULED",
               GroupClass.start_time > (now or datetime.now()))
        .order_by(GroupClass.start_time)
    )
    return list(session.scalars(stmt))
