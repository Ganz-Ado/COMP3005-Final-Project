"""Rules enforced in the database, row locking, duplicate entries, seed data and CLI input."""
import builtins
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import sessionmaker

from app import cli
from app.errors import BusinessRuleError
from app.services import member_service as members
from models import PTSession


# ---- Trigger 3: a class always fits its room and its registrations ----------
def direct_update(session, sql):
    with pytest.raises(DBAPIError) as err:
        session.execute(text(sql))
        session.flush()
    session.rollback()
    return str(err.value.orig)


def test_capacity_cannot_drop_below_registrations_even_in_psql(session, find):
    hiit = find.group_class("HIIT Blast")  # 3 registered
    msg = direct_update(session, f"UPDATE group_class SET capacity = 2 WHERE class_id = {hiit.class_id}")
    assert "below its 3 registrations" in msg


def test_capacity_cannot_exceed_room_even_in_psql(session, find):
    pilates = find.group_class("Core Pilates")  # Studio C holds 8
    msg = direct_update(session, f"UPDATE group_class SET capacity = 9 WHERE class_id = {pilates.class_id}")
    assert "exceeds room capacity 8" in msg


def test_class_cannot_move_to_a_training_room_even_in_psql(session, find):
    pilates, tr1 = find.group_class("Core Pilates"), find.room("Training Room 1")
    msg = direct_update(session, f"UPDATE group_class SET room_id = {tr1.room_id} "
                                 f"WHERE class_id = {pilates.class_id}")
    assert "need a studio" in msg


def test_valid_direct_update_still_works(session, find):
    hiit = find.group_class("HIIT Blast")
    session.execute(text(f"UPDATE group_class SET capacity = 10 WHERE class_id = {hiit.class_id}"))
    session.commit()


# ---- Member row locking --------------------------------------------------------
def test_class_registration_waits_for_a_members_open_booking(session, engine, find):
    """While one transaction holds the member lock, a class registration cannot proceed."""
    felix = find.member("Felix")
    other = sessionmaker(bind=engine)()
    try:
        other.execute(text(f"SELECT 1 FROM member WHERE member_id = {felix.member_id} FOR UPDATE"))
        session.execute(text("SET LOCAL lock_timeout = '300ms'"))
        with pytest.raises(OperationalError, match="lock timeout"):
            members.register_for_class.__wrapped__(
                session, felix.member_id, find.group_class("Morning Yoga Flow").class_id)
        session.rollback()
    finally:
        other.rollback()
        other.close()


def test_reschedule_waits_for_a_members_open_booking(session, engine, find):
    alice = find.member("Alice")
    pt = members.upcoming_pt_sessions(session, alice.member_id)[0]
    other = sessionmaker(bind=engine)()
    try:
        other.execute(text(f"SELECT 1 FROM member WHERE member_id = {alice.member_id} FOR UPDATE"))
        session.execute(text("SET LOCAL lock_timeout = '300ms'"))
        with pytest.raises(OperationalError, match="lock timeout"):
            members.reschedule_pt_session.__wrapped__(
                session, alice.member_id, pt.session_id, pt.start_time + timedelta(minutes=30))
        session.rollback()
    finally:
        other.rollback()
        other.close()


# ---- Duplicate health entries --------------------------------------------------
def test_identical_entry_within_ten_minutes_is_rejected(session, find):
    alice = find.member("Alice")
    first = members.log_health_metric(session, alice.member_id, weight_kg="69.5", heart_rate_bpm=61)
    with pytest.raises(BusinessRuleError, match=f"matches entry #{first.entry_no}"):
        members.log_health_metric(session, alice.member_id, weight_kg="69.5", heart_rate_bpm=61)


def test_different_values_or_later_time_are_not_duplicates(session, find):
    alice = find.member("Alice")
    members.log_health_metric(session, alice.member_id, weight_kg="69.5", heart_rate_bpm=61)
    members.log_health_metric(session, alice.member_id, weight_kg="69.5", heart_rate_bpm=62)
    members.log_health_metric(session, alice.member_id, weight_kg="69.5", heart_rate_bpm=61,
                              recorded_at=datetime.now() - timedelta(hours=1))


# ---- Seed data -----------------------------------------------------------------
def test_completed_session_falls_on_a_day_marcus_works(session):
    past = session.scalar(select(PTSession).where(PTSession.status == "COMPLETED"))
    assert past.start_time.isoweekday() <= 5
    assert past.start_time.date() < date.today()


# ---- CLI input -----------------------------------------------------------------
def test_availability_kind_must_be_w_or_o(monkeypatch, capsys):
    answers = iter(["x", "", "weekly"])
    monkeypatch.setattr(builtins, "input", lambda prompt="": next(answers))
    assert cli.ask_kind() == "W"
    assert "Please type W or O." in capsys.readouterr().out
