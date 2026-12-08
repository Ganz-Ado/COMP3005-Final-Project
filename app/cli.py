"""Role-based command-line interface.

Each role logs in with its email and only sees its own menu, so members,
trainers and admins can only reach the operations meant for them.
(Authentication is simulated: there are no passwords in this project.)
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, time
from typing import Callable, Iterable, Sequence

from sqlalchemy.orm import Session

from app import db
from app.errors import BusinessRuleError
from app.services import admin_service, member_service, trainer_service
from models import DAY_NAMES, GENDERS, PTSession

# ----------------------------------------------------------------------------
# Small input/output helpers
# ----------------------------------------------------------------------------
LINE = "-" * 72


def table(headers: Sequence[str], rows: Iterable[Sequence]) -> None:
    rows = [["" if v is None else str(v) for v in row] for row in rows]
    if not rows:
        print("  (nothing to show)")
        return
    widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]
    print("  " + "  ".join(h.ljust(w) for h, w in zip(headers, widths)))
    print("  " + "  ".join("-" * w for w in widths))
    for r in rows:
        print("  " + "  ".join(v.ljust(w) for v, w in zip(r, widths)))


def ask(label: str, *, optional: bool = False) -> str | None:
    while True:
        value = input(f"  {label}: ").strip()
        if value or optional:
            return value or None
        print("  This field is required.")


def ask_parsed(label: str, parse: Callable[[str], object], hint: str, *, optional: bool = False):
    while True:
        raw = ask(f"{label} ({hint})" + (" [blank to skip]" if optional else ""), optional=optional)
        if raw is None:
            return None
        try:
            return parse(raw)
        except ValueError:
            print(f"  Please use the format {hint}.")


def ask_int(label: str, *, optional: bool = False) -> int | None:
    return ask_parsed(label, int, "number", optional=optional)


def ask_date(label: str, *, optional: bool = False) -> date | None:
    return ask_parsed(label, date.fromisoformat, "YYYY-MM-DD", optional=optional)


def ask_time(label: str) -> time:
    return ask_parsed(label, lambda s: datetime.strptime(s, "%H:%M").time(), "HH:MM")


def ask_datetime(label: str, *, optional: bool = False) -> datetime | None:
    return ask_parsed(label, lambda s: datetime.strptime(s, "%Y-%m-%d %H:%M"),
                      "YYYY-MM-DD HH:MM", optional=optional)


def ask_kind() -> str:
    """Ask for an availability kind until the answer is W (weekly) or O (one-off)."""
    while True:
        kind = (ask("Kind: W = weekly, O = one-off") or "").strip().upper()[:1]
        if kind in {"W", "O"}:
            return kind
        print("  Please type W or O.")


def ok(message: str) -> None:
    print(f"\n  OK: {message}")


def run(session: Session, action: Callable[[], None]) -> None:
    """Run one menu action; business-rule violations are shown, not raised."""
    session.expire_all()  # always read fresh data (another window may have changed it)
    try:
        action()
    except BusinessRuleError as exc:
        print(f"\n  REJECTED: {exc}")


def menu(session: Session, title: str, options: dict[str, tuple[str, Callable[[], None]]]) -> None:
    while True:
        print(f"\n{LINE}\n {title}\n{LINE}")
        for key, (label, _) in options.items():
            print(f"  {key}) {label}")
        print("  0) Back / log out")
        choice = input("  Choose: ").strip()
        if choice == "0":
            return
        if choice in options:
            run(session, options[choice][1])
        else:
            print("  Unknown option.")


def fmt_slot(start: datetime, end: datetime) -> str:
    return f"{start:%a %Y-%m-%d %H:%M}-{end:%H:%M}"


# ----------------------------------------------------------------------------
# Member menu
# ----------------------------------------------------------------------------
def member_menu(session: Session, member_id: int, name: str) -> None:
    def log_metrics():
        print("  Leave a field blank if you did not measure it.")
        metric = member_service.log_health_metric(
            session, member_id,
            weight_kg=ask("Weight (kg)", optional=True),
            height_cm=ask("Height (cm)", optional=True),
            heart_rate_bpm=ask("Resting heart rate (bpm)", optional=True),
            body_fat_pct=ask("Body fat (%)", optional=True),
        )
        ok(f"Saved as entry #{metric.entry_no} at {metric.recorded_at:%Y-%m-%d %H:%M}. "
           "Earlier entries are kept.")

    def show_history():
        rows = member_service.health_history(session, member_id)
        table(["Entry", "Recorded", "Weight kg", "Height cm", "HR bpm", "Body fat %"],
              [(m.entry_no, f"{m.recorded_at:%Y-%m-%d %H:%M}", m.weight_kg, m.height_cm,
                m.heart_rate_bpm, m.body_fat_pct) for m in rows])

    def show_trainers():
        table(["ID", "Trainer", "Specialty"],
              [(t.trainer_id, t.full_name, t.specialty) for t in member_service.list_trainers(session)])

    def book():
        show_trainers()
        trainer_id = ask_int("Trainer ID")
        start = ask_datetime("Start")
        minutes = ask_int("Duration in minutes (30-120)")
        pt = member_service.book_pt_session(session, member_id, trainer_id, start, minutes)
        ok(f"PT session #{pt.session_id} with {pt.trainer.full_name}, "
           f"{fmt_slot(pt.start_time, pt.end_time)} in {pt.room.name}.")

    def show_sessions():
        rows = member_service.upcoming_pt_sessions(session, member_id)
        table(["ID", "When", "Trainer", "Room"],
              [(s.session_id, fmt_slot(s.start_time, s.end_time), s.trainer.full_name, s.room.name)
               for s in rows])

    def reschedule():
        show_sessions()
        session_id = ask_int("Session ID to move")
        start = ask_datetime("New start")
        minutes = ask_int("New duration in minutes", optional=True)
        pt = member_service.reschedule_pt_session(session, member_id, session_id, start, minutes)
        ok(f"Session #{pt.session_id} moved to {fmt_slot(pt.start_time, pt.end_time)} in {pt.room.name}.")

    def cancel():
        show_sessions()
        pt = member_service.cancel_pt_session(session, member_id, ask_int("Session ID to cancel"))
        ok(f"Session #{pt.session_id} cancelled.")

    def browse_and_register():
        rows = member_service.open_classes(session)
        table(["ID", "Class", "When", "Trainer", "Room", "Spots"],
              [(c.class_id, c.name, fmt_slot(c.start_time, c.end_time), c.trainer.full_name,
                c.room.name, f"{taken}/{c.capacity}") for c, taken in rows])
        class_id = ask_int("Class ID to register for (blank to go back)", optional=True)
        if class_id is not None:
            enrollment = member_service.register_for_class(session, member_id, class_id)
            ok(f"Registered for '{enrollment.group_class.name}'.")

    def show_classes():
        table(["ID", "Class", "When", "Room"],
              [(c.class_id, c.name, fmt_slot(c.start_time, c.end_time), c.room.name)
               for c in member_service.my_classes(session, member_id)])

    menu(session, f"MEMBER: {name}", {
        "1": ("Log health metrics", log_metrics),
        "2": ("View health history", show_history),
        "3": ("Book a PT session", book),
        "4": ("Reschedule a PT session", reschedule),
        "5": ("Cancel a PT session", cancel),
        "6": ("My upcoming PT sessions", show_sessions),
        "7": ("Browse and register for group classes", browse_and_register),
        "8": ("My registered classes", show_classes),
    })


# ----------------------------------------------------------------------------
# Trainer menu
# ----------------------------------------------------------------------------
def trainer_menu(session: Session, trainer_id: int, name: str) -> None:
    def show_availability():
        table(["ID", "Window"],
              [(w.availability_id, w.describe())
               for w in trainer_service.list_availability(session, trainer_id)])

    def add_window():
        if ask_kind() == "W":
            print("  " + ", ".join(f"{k}={v[:3]}" for k, v in DAY_NAMES.items()))
            extra = {"kind": "WEEKLY", "day_of_week": ask_int("Day of week")}
        else:
            extra = {"kind": "ONE_OFF", "specific_date": ask_date("Date")}
        window = trainer_service.add_availability(
            session, trainer_id, start_time=ask_time("From"), end_time=ask_time("To"), **extra)
        ok(f"Added window #{window.availability_id}: {window.describe()}.")

    def change_window():
        show_availability()
        window = trainer_service.update_availability(
            session, trainer_id, ask_int("Window ID"),
            start_time=ask_time("New start"), end_time=ask_time("New end"))
        ok(f"Window #{window.availability_id} is now {window.describe()}.")

    def remove_window():
        show_availability()
        availability_id = ask_int("Window ID to remove")
        trainer_service.remove_availability(session, trainer_id, availability_id)
        ok(f"Window #{availability_id} removed.")

    def show_schedule():
        entries = trainer_service.trainer_schedule(session, trainer_id)
        table(["Type", "ID", "When", "Room", "What", "People"],
              [(e.item_type, e.item_id, fmt_slot(e.start_time, e.end_time), e.room_name,
                e.title, f"{e.participants}/{e.capacity}") for e in entries])

    menu(session, f"TRAINER: {name}", {
        "1": ("View my availability", show_availability),
        "2": ("Add an availability window", add_window),
        "3": ("Change an availability window", change_window),
        "4": ("Remove an availability window", remove_window),
        "5": ("View my schedule (PT sessions and classes)", show_schedule),
    })


# ----------------------------------------------------------------------------
# Admin menu
# ----------------------------------------------------------------------------
def admin_menu(session: Session, admin_id: int, name: str) -> None:
    def show_rooms():
        table(["ID", "Room", "Type", "Capacity"],
              [(r.room_id, r.name, r.room_type, r.capacity) for r in admin_service.list_rooms(session)])

    def show_bookings():
        rows = []
        for b in admin_service.upcoming_bookings(session):
            if isinstance(b, PTSession):
                rows.append(("PT", b.session_id, fmt_slot(b.start_time, b.end_time),
                             f"{b.member.full_name} with {b.trainer.full_name}", b.room.name))
            else:
                rows.append(("CLASS", b.class_id, fmt_slot(b.start_time, b.end_time),
                             f"{b.name} ({b.trainer.full_name}, cap {b.capacity})", b.room.name))
        table(["Type", "ID", "When", "Booking", "Room"], rows)

    def reassign():
        show_bookings()
        item_type = (ask("Booking type (PT or CLASS)") or "").upper()
        item_id = ask_int("Booking ID")
        show_rooms()
        booking = admin_service.reassign_room(session, admin_id, item_type=item_type,
                                              item_id=item_id, new_room_id=ask_int("New room ID"))
        ok(f"{item_type} #{item_id} now in {booking.room.name} "
           f"({fmt_slot(booking.start_time, booking.end_time)}).")

    def show_trainers():
        table(["ID", "Trainer", "Specialty"],
              [(t.trainer_id, t.full_name, t.specialty) for t in member_service.list_trainers(session)])

    def create():
        name_ = ask("Class name")
        show_trainers()
        trainer_id = ask_int("Trainer ID")
        show_rooms()
        group_class = admin_service.create_class(
            session, admin_id, name=name_, trainer_id=trainer_id, room_id=ask_int("Room ID"),
            start=ask_datetime("Start"), duration_minutes=ask_int("Duration in minutes (30-180)"),
            capacity=ask_int("Capacity"))
        ok(f"Class #{group_class.class_id} '{group_class.name}' created: "
           f"{fmt_slot(group_class.start_time, group_class.end_time)}, {group_class.room.name}.")

    def update():
        show_bookings()
        class_id = ask_int("Class ID")
        print("  Leave a field blank to keep its current value.")
        group_class = admin_service.update_class(
            session, admin_id, class_id,
            start=ask_datetime("New start", optional=True),
            duration_minutes=ask_int("New duration in minutes", optional=True),
            trainer_id=ask_int("New trainer ID", optional=True),
            capacity=ask_int("New capacity", optional=True))
        ok(f"Class #{group_class.class_id}: {fmt_slot(group_class.start_time, group_class.end_time)}, "
           f"{group_class.trainer.full_name}, capacity {group_class.capacity}.")

    def cancel():
        show_bookings()
        group_class = admin_service.cancel_class(session, admin_id, ask_int("Class ID to cancel"))
        ok(f"Class #{group_class.class_id} '{group_class.name}' cancelled.")

    menu(session, f"ADMIN: {name}", {
        "1": ("List upcoming bookings", show_bookings),
        "2": ("Room booking: move a PT session or class to another room", reassign),
        "3": ("Create a group class", create),
        "4": ("Update a group class (time, trainer, capacity)", update),
        "5": ("Cancel a group class", cancel),
        "6": ("List rooms", show_rooms),
    })


# ----------------------------------------------------------------------------
# Login / registration
# ----------------------------------------------------------------------------
def register(session: Session) -> None:
    def action():
        first_name, last_name = ask("First name"), ask("Last name")
        email = ask("Email")
        date_of_birth = ask_date("Date of birth")
        print("  Genders: " + ", ".join(f"{i}={g}" for i, g in enumerate(GENDERS, start=1)))
        gender_no = ask_int("Gender number")
        phone = ask("Phone", optional=True)
        member = member_service.register_member(
            session, first_name=first_name, last_name=last_name, email=email,
            date_of_birth=date_of_birth, phone=phone,
            gender=GENDERS[gender_no - 1] if 1 <= gender_no <= len(GENDERS) else "?",
        )
        ok(f"Welcome, {member.full_name}! Your member ID is {member.member_id}.")

    run(session, action)


def main() -> None:
    try:
        _main()
    except (EOFError, KeyboardInterrupt):
        print("\n  Goodbye.")


def _main() -> None:
    parser = argparse.ArgumentParser(description="Health and Fitness Club Management System")
    parser.add_argument("--echo", action="store_true", help="print the SQL generated by the ORM")
    args = parser.parse_args()
    db.init_engine(echo=args.echo or None)

    with db.new_session() as session:
        while True:
            print(f"\n{LINE}\n HEALTH AND FITNESS CLUB\n{LINE}")
            print("  1) Log in as member\n  2) Register as a new member\n"
                  "  3) Log in as trainer\n  4) Log in as admin\n  0) Exit")
            choice = input("  Choose: ").strip()
            if choice == "0":
                return
            if choice == "2":
                register(session)
                continue
            if choice not in {"1", "3", "4"}:
                print("  Unknown option.")
                continue
            email = ask("Email")
            if choice == "1" and (m := member_service.find_member_by_email(session, email)):
                member_menu(session, m.member_id, m.full_name)
            elif choice == "3" and (t := trainer_service.find_trainer_by_email(session, email)):
                trainer_menu(session, t.trainer_id, t.full_name)
            elif choice == "4" and (a := admin_service.find_admin_by_email(session, email)):
                admin_menu(session, a.admin_id, a.full_name)
            else:
                print("  No account with that email for this role.")
            session.rollback()  # end any read-only transaction left open by the menus


if __name__ == "__main__":
    main()
