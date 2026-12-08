"""Create the schema and load sample data, entirely through the ORM.

    python -m app.seed

1. Base.metadata.drop_all() / create_all() build every table, constraint,
   index, trigger and the view from the entity classes (no DDL.sql).
2. Sample rows are inserted as Python objects (no DML.sql). Classes, PT
   sessions and registrations go through the same service functions the
   application uses, so the sample data obeys every business rule.

All dates are relative to today, so upcoming bookings are always in the future.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import db
from app.services import admin_service, member_service
from models import (
    Admin,
    Base,
    Enrollment,
    GroupClass,
    HealthMetric,
    Member,
    PTSession,
    Room,
    Trainer,
    TrainerAvailability,
)

MON, TUE, WED, THU, FRI, SAT, SUN = range(1, 8)


def next_weekday(today: date, iso_dow: int) -> date:
    """The first date strictly after today that falls on iso_dow."""
    days_ahead = (iso_dow - today.isoweekday()) % 7 or 7
    return today + timedelta(days=days_ahead)


def at(day: date, hh: int, mm: int = 0) -> datetime:
    return datetime.combine(day, time(hh, mm))


def reset_schema(engine) -> None:
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


def populate(session: Session, today: date | None = None) -> None:
    today = today or date.today()

    # ---- People and rooms: plain ORM inserts --------------------------------
    admins = [
        Admin(first_name="Avery", last_name="Brooks", email="avery.brooks@fitclub.ca"),
        Admin(first_name="Jordan", last_name="Lee", email="jordan.lee@fitclub.ca"),
        Admin(first_name="Sam", last_name="Patel", email="sam.patel@fitclub.ca"),
    ]
    trainers = [
        Trainer(first_name="Marcus", last_name="Reid", email="marcus.reid@fitclub.ca",
                phone="613-555-0101", specialty="Strength and conditioning"),
        Trainer(first_name="Priya", last_name="Nair", email="priya.nair@fitclub.ca",
                phone="613-555-0102", specialty="Yoga and mobility"),
        Trainer(first_name="Daniel", last_name="Okafor", email="daniel.okafor@fitclub.ca",
                phone="613-555-0103", specialty="HIIT"),
        Trainer(first_name="Elena", last_name="Rossi", email="elena.rossi@fitclub.ca",
                phone="613-555-0104", specialty="Pilates"),
    ]
    rooms = [
        Room(name="Studio A", room_type="STUDIO", capacity=20),
        Room(name="Studio B", room_type="STUDIO", capacity=12),
        Room(name="Studio C", room_type="STUDIO", capacity=8),
        Room(name="Training Room 1", room_type="TRAINING", capacity=2),
        Room(name="Training Room 2", room_type="TRAINING", capacity=3),
    ]
    members = [
        Member(first_name="Alice", last_name="Martin", email="alice.martin@example.com",
               date_of_birth=date(1995, 4, 12), gender="Female", phone="613-555-0201"),
        Member(first_name="Brian", last_name="Tremblay", email="brian.tremblay@example.com",
               date_of_birth=date(1988, 9, 30), gender="Male", phone="613-555-0202"),
        Member(first_name="Chloe", last_name="Gagnon", email="chloe.gagnon@example.com",
               date_of_birth=date(2001, 1, 22), gender="Female"),
        Member(first_name="Dev", last_name="Sharma", email="dev.sharma@example.com",
               date_of_birth=date(1992, 6, 5), gender="Male", phone="613-555-0204"),
        Member(first_name="Emma", last_name="Wilson", email="emma.wilson@example.com",
               date_of_birth=date(1979, 11, 17), gender="Female"),
        Member(first_name="Felix", last_name="Nguyen", email="felix.nguyen@example.com",
               date_of_birth=date(1999, 3, 8), gender="Prefer not to say"),
    ]
    session.add_all([*admins, *trainers, *rooms, *members])
    session.flush()
    marcus, priya, daniel, elena = trainers
    studio_a, studio_b, studio_c, _tr1, _tr2 = rooms
    alice, brian, chloe, dev, emma, felix = members
    avery = admins[0]

    # ---- Health history: several entries per member (weak entity) ----------
    history = {
        alice: [(-90, 72.4, 168, 68, 27.5), (-45, 70.9, 168, 65, 26.1), (-7, 69.8, 168, 62, 25.0)],
        brian: [(-60, 91.2, 182, 74, 24.0), (-10, 89.5, 182, 71, 23.2)],
        chloe: [(-20, 58.3, 163, 70, None)],
        dev: [(-30, 80.0, 175, 66, 19.5), (-3, 79.1, 175, None, 19.0)],
    }
    for member, rows in history.items():
        for entry_no, (days, kg, cm, bpm, fat) in enumerate(rows, start=1):
            member.health_metrics.append(HealthMetric(
                entry_no=entry_no, recorded_at=at(today + timedelta(days=days), 7, 30),
                weight_kg=kg, height_cm=cm, heart_rate_bpm=bpm, body_fat_pct=fat))

    # ---- Availability: weekly slots and one one-off window -----------------
    def weekly(trainer, days, start, end):
        for d in days:
            trainer.availabilities.append(TrainerAvailability(
                kind="WEEKLY", day_of_week=d, start_time=time(start), end_time=time(end)))

    weekly(marcus, [MON, TUE, WED, THU, FRI], 7, 12)
    weekly(marcus, [MON, WED], 16, 20)
    weekly(priya, [MON, TUE, WED, THU, FRI], 9, 17)
    weekly(daniel, [TUE, THU], 12, 20)
    weekly(daniel, [SAT], 9, 13)
    weekly(elena, [MON, WED, FRI], 10, 18)
    elena.availabilities.append(TrainerAvailability(
        kind="ONE_OFF", specific_date=next_weekday(today, SUN), start_time=time(10), end_time=time(14)))

    # One past, completed session so trainers' history is not empty.
    # Most recent weekday (Mon-Fri, when Marcus works) at least 3 days ago.
    past_day = today - timedelta(days=3)
    while past_day.isoweekday() > FRI:
        past_day -= timedelta(days=1)
    session.add(PTSession(member=alice, trainer=marcus, room=_tr1, status="COMPLETED",
                          start_time=at(past_day, 8), end_time=at(past_day, 9)))
    session.commit()

    # ---- Classes, PT sessions and registrations: through the services ------
    def make_class(name, trainer, room, dow, hh, minutes, capacity, mm=0):
        return admin_service.create_class(
            session, avery.admin_id, name=name, trainer_id=trainer.trainer_id,
            room_id=room.room_id, start=at(next_weekday(today, dow), hh, mm),
            duration_minutes=minutes, capacity=capacity)

    yoga = make_class("Morning Yoga Flow", priya, studio_a, MON, 9, 60, 15)
    hiit = make_class("HIIT Blast", daniel, studio_b, TUE, 18, 45, 3)   # small: fills up
    pilates = make_class("Core Pilates", elena, studio_c, WED, 11, 60, 8)
    strength = make_class("Strength Circuit", marcus, studio_a, WED, 17, 60, 12)
    make_class("Weekend Power", daniel, studio_b, SAT, 10, 60, 10)

    for member, group_class in [
        (alice, yoga), (dev, yoga), (emma, yoga),
        (alice, hiit), (brian, hiit), (chloe, hiit),          # HIIT Blast is now full
        (chloe, pilates), (emma, pilates),
        (brian, strength), (dev, strength),
    ]:
        member_service.register_for_class(session, member.member_id, group_class.class_id)

    for member, trainer, dow, hh, minutes in [
        (alice, marcus, THU, 8, 60),
        (brian, marcus, FRI, 9, 60),
        (dev, priya, TUE, 10, 45),
        (emma, elena, FRI, 12, 60),
        (felix, daniel, THU, 13, 60),
    ]:
        member_service.book_pt_session(session, member.member_id, trainer.trainer_id,
                                       at(next_weekday(today, dow), hh), minutes)


def summary(session: Session) -> list[tuple[str, int]]:
    tables = [Admin, Trainer, Member, Room, HealthMetric, TrainerAvailability,
              GroupClass, Enrollment, PTSession]
    return [(t.__tablename__, session.scalar(select(func.count()).select_from(t))) for t in tables]


def main() -> None:
    parser = argparse.ArgumentParser(description="Rebuild the schema and load sample data.")
    parser.add_argument("--echo", action="store_true", help="print the SQL the ORM runs")
    args = parser.parse_args()

    engine = db.init_engine(echo=args.echo)
    reset_schema(engine)
    with db.new_session() as session:
        populate(session)
        print("Schema created and sample data loaded:")
        for table, count in summary(session):
            print(f"  {table:<22}{count:>4} rows")


if __name__ == "__main__":
    main()
