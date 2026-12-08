"""Member operations: success and failure cases."""
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.errors import BusinessRuleError
from app.services import admin_service as admin
from app.services import member_service as svc
from models import Enrollment, HealthMetric, Member
from tests.helpers import MON, THU, TUE, upcoming


# ---- 1. User Registration ---------------------------------------------------
def test_register_member_normalises_and_saves(session):
    m = svc.register_member(session, first_name=" Zoe ", last_name="Park",
                            email="Zoe.Park@Example.com", date_of_birth=date(2000, 5, 1),
                            gender="Female")
    assert m.member_id is not None
    assert (m.first_name, m.email) == ("Zoe", "zoe.park@example.com")


def test_register_rejects_duplicate_email_ignoring_case(session):
    with pytest.raises(BusinessRuleError, match="already registered"):
        svc.register_member(session, first_name="A", last_name="M",
                            email="ALICE.MARTIN@example.com", date_of_birth=date(1990, 1, 1),
                            gender="Female")


@pytest.mark.parametrize("override, message", [
    ({"date_of_birth": date.today() + timedelta(days=1)}, "future"),
    ({"date_of_birth": date.today() - timedelta(days=365 * 10)}, "at least 16"),
    ({"email": "not-an-email"}, "valid email"),
    ({"first_name": "   "}, "required"),
    ({"gender": "Robot"}, "Gender must be"),
])
def test_register_validation(session, override, message):
    fields = dict(first_name="Kim", last_name="Doe", email="kim.doe@example.com",
                  date_of_birth=date(1990, 1, 1), gender="Other")
    fields.update(override)
    with pytest.raises(BusinessRuleError, match=message):
        svc.register_member(session, **fields)


def test_unique_constraint_is_the_database_backstop(session):
    session.add(Member(first_name="Copy", last_name="Cat", email="alice.martin@example.com",
                       date_of_birth=date(1990, 1, 1), gender="Other"))
    with pytest.raises(IntegrityError, match="uq_member_email"):
        session.commit()
    session.rollback()


# ---- 2. Health History --------------------------------------------------------
def test_new_metric_is_appended_and_history_is_kept(session, find):
    alice = find.member("Alice")
    before = [(h.entry_no, h.weight_kg) for h in svc.health_history(session, alice.member_id)]
    new = svc.log_health_metric(session, alice.member_id, weight_kg="69.1", heart_rate_bpm=60)
    after = svc.health_history(session, alice.member_id)

    assert new.entry_no == len(before) + 1
    assert [(h.entry_no, h.weight_kg) for h in after[:-1]] == before  # nothing overwritten
    assert after[-1].weight_kg == Decimal("69.10")


def test_entry_numbers_restart_for_each_member(session, find):
    felix = find.member("Felix")  # no history yet
    first = svc.log_health_metric(session, felix.member_id, weight_kg=75)
    second = svc.log_health_metric(session, felix.member_id, body_fat_pct=18)
    assert (first.entry_no, second.entry_no) == (1, 2)


@pytest.mark.parametrize("kwargs, message", [
    ({}, "at least one"),
    ({"heart_rate_bpm": 300}, "between 25 and 250"),
    ({"weight_kg": "abc"}, "must be a number"),
    ({"weight_kg": 70, "recorded_at": datetime.now() + timedelta(days=1)}, "future"),
])
def test_metric_validation(session, find, kwargs, message):
    with pytest.raises(BusinessRuleError, match=message):
        svc.log_health_metric(session, find.member("Alice").member_id, **kwargs)


def test_check_constraint_is_the_database_backstop(session, find):
    session.add(HealthMetric(member_id=find.member("Felix").member_id, entry_no=1,
                             recorded_at=datetime.now(), heart_rate_bpm=300))
    with pytest.raises(IntegrityError, match="heart_rate_range"):
        session.commit()
    session.rollback()


# ---- 3. PT Session Scheduling ---------------------------------------------------
def test_book_pt_session_assigns_a_free_training_room(session, find):
    pt = svc.book_pt_session(session, find.member("Chloe").member_id,
                             find.trainer("Priya").trainer_id, upcoming(THU, 10), 60)
    assert pt.status == "SCHEDULED"
    assert pt.room.room_type == "TRAINING"
    assert pt.end_time - pt.start_time == timedelta(minutes=60)


def test_book_outside_trainer_availability(session, find):
    with pytest.raises(BusinessRuleError, match="not available"):
        svc.book_pt_session(session, find.member("Chloe").member_id,
                            find.trainer("Priya").trainer_id, upcoming(THU, 18), 60)


def test_book_when_trainer_already_booked(session, find):
    # Alice already has Marcus on Thursday 08:00-09:00.
    with pytest.raises(BusinessRuleError, match="Trainer conflict"):
        svc.book_pt_session(session, find.member("Chloe").member_id,
                            find.trainer("Marcus").trainer_id, upcoming(THU, 8, 30), 60)


def test_book_when_member_is_in_a_class(session, find):
    # Alice is registered for Morning Yoga Flow, Monday 09:00-10:00.
    with pytest.raises(BusinessRuleError, match="Member conflict"):
        svc.book_pt_session(session, find.member("Alice").member_id,
                            find.trainer("Marcus").trainer_id, upcoming(MON, 9, 30), 60)


def test_book_when_no_training_room_is_free(session, find):
    start = upcoming(MON, 16)
    svc.book_pt_session(session, find.member("Chloe").member_id, find.trainer("Marcus").trainer_id, start, 60)
    svc.book_pt_session(session, find.member("Dev").member_id, find.trainer("Priya").trainer_id, start, 60)
    with pytest.raises(BusinessRuleError, match="No training room is free"):
        svc.book_pt_session(session, find.member("Emma").member_id,
                            find.trainer("Elena").trainer_id, start, 60)


@pytest.mark.parametrize("start, minutes, message", [
    (datetime.now() - timedelta(days=1), 60, "future"),
    (upcoming(THU, 10), 20, "between 30 and 120"),
])
def test_book_invalid_slot(session, find, start, minutes, message):
    with pytest.raises(BusinessRuleError, match=message):
        svc.book_pt_session(session, find.member("Chloe").member_id,
                            find.trainer("Priya").trainer_id, start, minutes)


def test_reschedule_may_overlap_its_own_old_slot(session, find):
    alice = find.member("Alice")
    pt = svc.upcoming_pt_sessions(session, alice.member_id)[0]  # Thursday 08:00 with Marcus
    old_room = pt.room_id
    moved = svc.reschedule_pt_session(session, alice.member_id, pt.session_id, upcoming(THU, 8, 30))
    assert moved.start_time == upcoming(THU, 8, 30)
    assert moved.room_id == old_room  # keeps its room when still free


def test_reschedule_into_a_conflict(session, find):
    alice = find.member("Alice")
    pt = svc.upcoming_pt_sessions(session, alice.member_id)[0]
    with pytest.raises(BusinessRuleError, match="Member conflict"):
        svc.reschedule_pt_session(session, alice.member_id, pt.session_id, upcoming(MON, 9))


def test_member_cannot_touch_another_members_session(session, find):
    pt = svc.upcoming_pt_sessions(session, find.member("Alice").member_id)[0]
    with pytest.raises(BusinessRuleError, match="not found for this member"):
        svc.cancel_pt_session(session, find.member("Brian").member_id, pt.session_id)


def test_cancelling_frees_the_slot(session, find):
    alice, marcus = find.member("Alice"), find.trainer("Marcus")
    pt = svc.upcoming_pt_sessions(session, alice.member_id)[0]
    svc.cancel_pt_session(session, alice.member_id, pt.session_id)
    again = svc.book_pt_session(session, find.member("Chloe").member_id, marcus.trainer_id,
                                pt.start_time, 60)
    assert again.status == "SCHEDULED"


# ---- 4. Group Class Registration ---------------------------------------------------
def test_register_for_class(session, find):
    yoga = find.group_class("Morning Yoga Flow")
    enrollment = svc.register_for_class(session, find.member("Felix").member_id, yoga.class_id)
    assert enrollment.group_class.name == "Morning Yoga Flow"


def test_register_for_full_class(session, find):
    with pytest.raises(BusinessRuleError, match=r"full \(3/3\)"):
        svc.register_for_class(session, find.member("Felix").member_id,
                               find.group_class("HIIT Blast").class_id)


def test_register_twice(session, find):
    with pytest.raises(BusinessRuleError, match="already registered"):
        svc.register_for_class(session, find.member("Alice").member_id,
                               find.group_class("Morning Yoga Flow").class_id)


def test_register_for_class_that_clashes_with_own_pt_session(session, find):
    # Dev has PT with Priya on Tuesday 10:00-10:45.
    express = admin.create_class(session, find.admin().admin_id, name="Express Lift",
                                 trainer_id=find.trainer("Marcus").trainer_id,
                                 room_id=find.room("Studio C").room_id,
                                 start=upcoming(TUE, 10), duration_minutes=30, capacity=6)
    with pytest.raises(BusinessRuleError, match="Time conflict"):
        svc.register_for_class(session, find.member("Dev").member_id, express.class_id)


def test_register_for_cancelled_class(session, find):
    weekend = find.group_class("Weekend Power")
    admin.cancel_class(session, find.admin().admin_id, weekend.class_id)
    with pytest.raises(BusinessRuleError, match="cancelled"):
        svc.register_for_class(session, find.member("Felix").member_id, weekend.class_id)


def test_capacity_trigger_blocks_direct_inserts(session, find):
    """Bypass the service: the trigger inside PostgreSQL still refuses."""
    session.add(Enrollment(member_id=find.member("Felix").member_id,
                           class_id=find.group_class("HIIT Blast").class_id))
    with pytest.raises(DBAPIError, match="is full"):
        session.flush()
    session.rollback()
