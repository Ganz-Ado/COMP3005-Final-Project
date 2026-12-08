"""Administrative staff operations.

  7. Room Booking      reassign_room (changes only the room of a booking)
  8. Class Management  create_class, update_class, cancel_class
"""
from __future__ import annotations

from datetime import datetime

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
from models import Admin, Enrollment, GroupClass, PTSession, Room, Trainer

CLASS_MIN_MINUTES, CLASS_MAX_MINUTES = 30, 180


def find_admin_by_email(session: Session, email: str) -> Admin | None:
    return session.scalar(select(Admin).where(Admin.email == email.strip().lower()))


def _require_admin(session: Session, admin_id: int) -> Admin:
    admin = session.get(Admin, admin_id)
    if admin is None:
        raise BusinessRuleError("Only administrative staff can do this.")
    return admin


def _check_studio_fits(room: Room, capacity: int) -> None:
    """Group classes need a studio large enough for the class capacity."""
    if room.room_type != "STUDIO":
        raise BusinessRuleError(f"{room.name} is a training room; group classes need a studio.")
    if capacity > room.capacity:
        raise BusinessRuleError(
            f"{room.name} holds {room.capacity} people; a class of {capacity} does not fit."
        )


def _check_trainer_for_class(session, trainer: Trainer, start, end, ignore_class=None) -> None:
    if not trainer_is_available(session, trainer.trainer_id, start, end):
        raise BusinessRuleError(
            f"{trainer.full_name} is not available {start:%a %Y-%m-%d} {start:%H:%M}-{end:%H:%M}."
        )
    if clash := trainer_conflict(session, trainer.trainer_id, start, end, ignore_class=ignore_class):
        raise BusinessRuleError(f"Trainer conflict: {clash}.")


def _enrolled_count(session: Session, class_id: int) -> int:
    return session.scalar(
        select(func.count()).select_from(Enrollment).where(Enrollment.class_id == class_id)
    )


# --------------------------------------------------------------------------
# 7. Room Booking: move an existing PT session or class to another room
# --------------------------------------------------------------------------
@unit_of_work
def reassign_room(
    session: Session,
    admin_id: int,
    *,
    item_type: str,
    item_id: int,
    new_room_id: int,
    now: datetime | None = None,
) -> PTSession | GroupClass:
    _require_admin(session, admin_id)
    now = now or datetime.now()
    room = session.get(Room, new_room_id, with_for_update=True)
    if room is None:
        raise BusinessRuleError("Room not found.")

    item_type = item_type.upper()
    if item_type == "PT":
        booking = session.get(PTSession, item_id, with_for_update={"of": PTSession})
        if booking is None:
            raise BusinessRuleError("PT session not found.")
        if room.room_type != "TRAINING":
            raise BusinessRuleError(f"{room.name} is a studio; PT sessions need a training room.")
        ignore = {"ignore_session": booking.session_id}
    elif item_type == "CLASS":
        booking = session.get(GroupClass, item_id, with_for_update={"of": GroupClass})
        if booking is None:
            raise BusinessRuleError("Class not found.")
        _check_studio_fits(room, booking.capacity)
        ignore = {"ignore_class": booking.class_id}
    else:
        raise BusinessRuleError("Booking type must be PT or CLASS.")

    if booking.status != "SCHEDULED":
        raise BusinessRuleError(f"This booking is {booking.status}; only scheduled bookings can move.")
    if booking.start_time <= now:
        raise BusinessRuleError("This booking has already started.")
    if booking.room_id == room.room_id:
        raise BusinessRuleError(f"The booking is already in {room.name}.")
    if clash := room_conflict(session, room.room_id, booking.start_time, booking.end_time, **ignore):
        raise BusinessRuleError(f"{room.name} is already booked: {clash}.")

    booking.room = room  # time, trainer and participants are unchanged
    session.flush()
    return booking


def upcoming_bookings(session: Session, *, now: datetime | None = None) -> list[PTSession | GroupClass]:
    now = now or datetime.now()
    pts = session.scalars(select(PTSession).where(PTSession.status == "SCHEDULED",
                                                  PTSession.start_time > now))
    classes = session.scalars(select(GroupClass).where(GroupClass.status == "SCHEDULED",
                                                       GroupClass.start_time > now))
    return sorted([*pts, *classes], key=lambda b: b.start_time)


def list_rooms(session: Session) -> list[Room]:
    return list(session.scalars(select(Room).order_by(Room.room_id)))


# --------------------------------------------------------------------------
# 8. Class Management
# --------------------------------------------------------------------------
@unit_of_work
def create_class(
    session: Session,
    admin_id: int,
    *,
    name: str,
    trainer_id: int,
    room_id: int,
    start: datetime,
    duration_minutes: int,
    capacity: int,
    now: datetime | None = None,
) -> GroupClass:
    admin = _require_admin(session, admin_id)
    name = name.strip()
    if not name:
        raise BusinessRuleError("The class needs a name.")
    if capacity < 1:
        raise BusinessRuleError("Capacity must be at least 1.")
    end = validate_slot(start, duration_minutes, min_minutes=CLASS_MIN_MINUTES,
                        max_minutes=CLASS_MAX_MINUTES, now=now)

    trainer = session.get(Trainer, trainer_id, with_for_update=True)
    if trainer is None:
        raise BusinessRuleError("Trainer not found.")
    room = session.get(Room, room_id, with_for_update=True)
    if room is None:
        raise BusinessRuleError("Room not found.")

    _check_studio_fits(room, capacity)
    _check_trainer_for_class(session, trainer, start, end)
    if clash := room_conflict(session, room.room_id, start, end):
        raise BusinessRuleError(f"{room.name} is already booked: {clash}.")

    group_class = GroupClass(name=name, trainer=trainer, room=room, created_by=admin,
                             start_time=start, end_time=end, capacity=capacity)
    session.add(group_class)
    session.flush()
    return group_class


@unit_of_work
def update_class(
    session: Session,
    admin_id: int,
    class_id: int,
    *,
    start: datetime | None = None,
    duration_minutes: int | None = None,
    trainer_id: int | None = None,
    capacity: int | None = None,
    now: datetime | None = None,
) -> GroupClass:
    _require_admin(session, admin_id)
    now = now or datetime.now()
    group_class = session.get(GroupClass, class_id, with_for_update={"of": GroupClass})
    if group_class is None:
        raise BusinessRuleError("Class not found.")
    if group_class.status != "SCHEDULED":
        raise BusinessRuleError("Cancelled classes cannot be changed.")
    if group_class.start_time <= now:
        raise BusinessRuleError("This class has already started.")

    new_start = start or group_class.start_time
    minutes = duration_minutes or group_class.duration_minutes
    new_end = validate_slot(new_start, minutes, min_minutes=CLASS_MIN_MINUTES,
                            max_minutes=CLASS_MAX_MINUTES, now=now)
    new_trainer = group_class.trainer
    if trainer_id is not None:
        new_trainer = session.get(Trainer, trainer_id, with_for_update=True)
        if new_trainer is None:
            raise BusinessRuleError("Trainer not found.")
    new_capacity = group_class.capacity if capacity is None else capacity

    taken = _enrolled_count(session, class_id)
    if new_capacity < max(taken, 1):
        raise BusinessRuleError(
            f"{taken} members are already registered; capacity cannot go below {max(taken, 1)}."
        )
    _check_studio_fits(group_class.room, new_capacity)
    _check_trainer_for_class(session, new_trainer, new_start, new_end, ignore_class=class_id)
    if clash := room_conflict(session, group_class.room_id, new_start, new_end, ignore_class=class_id):
        raise BusinessRuleError(f"{group_class.room.name} is already booked: {clash}.")

    # A new time must not clash with any registered member's other bookings.
    time_changed = (new_start, new_end) != (group_class.start_time, group_class.end_time)
    if time_changed:
        clashes = []
        for member in group_class.members:
            if clash := member_conflict(session, member.member_id, new_start, new_end,
                                        ignore_class=class_id):
                clashes.append(f"{member.full_name} ({clash})")
        if clashes:
            raise BusinessRuleError("New time conflicts for registered members: " + "; ".join(clashes))

    group_class.start_time, group_class.end_time = new_start, new_end
    group_class.trainer = new_trainer
    group_class.capacity = new_capacity
    session.flush()
    return group_class


@unit_of_work
def cancel_class(session: Session, admin_id: int, class_id: int, *, now: datetime | None = None) -> GroupClass:
    _require_admin(session, admin_id)
    group_class = session.get(GroupClass, class_id, with_for_update={"of": GroupClass})
    if group_class is None:
        raise BusinessRuleError("Class not found.")
    if group_class.status != "SCHEDULED":
        raise BusinessRuleError("This class is already cancelled.")
    if group_class.start_time <= (now or datetime.now()):
        raise BusinessRuleError("This class has already started.")
    group_class.status = "CANCELLED"
    session.flush()
    return group_class
