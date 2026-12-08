"""Trainer operations: Set Availability and Schedule View."""
from datetime import time

import pytest
from sqlalchemy import select

from app.errors import BusinessRuleError
from app.services import admin_service as admin
from app.services import member_service as members
from app.services import trainer_service as svc
from models import TrainerAvailability
from tests.helpers import MON, SAT, SUN, THU, upcoming


def window(session, trainer, day_of_week):
    return session.scalar(select(TrainerAvailability).where(
        TrainerAvailability.trainer_id == trainer.trainer_id,
        TrainerAvailability.kind == "WEEKLY",
        TrainerAvailability.day_of_week == day_of_week))


# ---- 5. Set Availability ------------------------------------------------------
def test_add_weekly_window(session, find):
    w = svc.add_availability(session, find.trainer("Priya").trainer_id, kind="WEEKLY",
                             day_of_week=SAT, start_time=time(9), end_time=time(12))
    assert w.describe() == "Every Saturday 09:00-12:00"


def test_add_one_off_window_on_a_free_day(session, find):
    w = svc.add_availability(session, find.trainer("Priya").trainer_id, kind="ONE_OFF",
                             specific_date=upcoming(SUN, 0).date(),
                             start_time=time(10), end_time=time(12))
    assert w.kind == "ONE_OFF"


def test_touching_windows_do_not_overlap(session, find):
    # Priya already works Monday 09:00-17:00; 17:00-19:00 only touches it.
    svc.add_availability(session, find.trainer("Priya").trainer_id, kind="WEEKLY",
                         day_of_week=MON, start_time=time(17), end_time=time(19))


def test_overlapping_weekly_window_rejected_by_trigger(session, find):
    with pytest.raises(BusinessRuleError, match="trigger.*overlaps existing window"):
        svc.add_availability(session, find.trainer("Priya").trainer_id, kind="WEEKLY",
                             day_of_week=MON, start_time=time(16), end_time=time(18))


def test_one_off_window_overlapping_a_weekly_slot_rejected(session, find):
    with pytest.raises(BusinessRuleError, match="overlaps existing window"):
        svc.add_availability(session, find.trainer("Priya").trainer_id, kind="ONE_OFF",
                             specific_date=upcoming(MON, 0).date(),
                             start_time=time(8), end_time=time(10))


def test_trigger_also_checks_updates(session, find):
    marcus = find.trainer("Marcus")
    evening = session.scalar(select(TrainerAvailability).where(
        TrainerAvailability.trainer_id == marcus.trainer_id,
        TrainerAvailability.day_of_week == MON,
        TrainerAvailability.start_time == time(16)))
    with pytest.raises(BusinessRuleError, match="overlaps existing window"):
        svc.update_availability(session, marcus.trainer_id, evening.availability_id,
                                start_time=time(11), end_time=time(20))


@pytest.mark.parametrize("kwargs, message", [
    ({"kind": "WEEKLY", "day_of_week": MON, "start_time": time(12), "end_time": time(9)}, "before"),
    ({"kind": "WEEKLY", "day_of_week": 9, "start_time": time(9), "end_time": time(10)}, "day of week"),
    ({"kind": "ONE_OFF", "start_time": time(9), "end_time": time(10)}, "need a date"),
])
def test_invalid_windows(session, find, kwargs, message):
    with pytest.raises(BusinessRuleError, match=message):
        svc.add_availability(session, find.trainer("Priya").trainer_id, **kwargs)


def test_cannot_remove_a_window_that_has_bookings(session, find):
    priya = find.trainer("Priya")  # teaches Morning Yoga Flow on Monday 09:00
    with pytest.raises(BusinessRuleError, match="Morning Yoga Flow"):
        svc.remove_availability(session, priya.trainer_id, window(session, priya, MON).availability_id)


def test_cannot_shrink_a_window_under_a_booking(session, find):
    priya = find.trainer("Priya")
    with pytest.raises(BusinessRuleError, match="outside your availability"):
        svc.update_availability(session, priya.trainer_id, window(session, priya, MON).availability_id,
                                start_time=time(10), end_time=time(17))


def test_remove_a_window_without_bookings(session, find):
    priya = find.trainer("Priya")  # nothing booked on Thursdays
    svc.remove_availability(session, priya.trainer_id, window(session, priya, THU).availability_id)
    assert window(session, priya, THU) is None


def test_trainer_cannot_edit_another_trainers_window(session, find):
    other = window(session, find.trainer("Priya"), THU)
    with pytest.raises(BusinessRuleError, match="not found for this trainer"):
        svc.remove_availability(session, find.trainer("Marcus").trainer_id, other.availability_id)


# ---- 6. Schedule View ------------------------------------------------------------
def test_schedule_view_merges_pt_sessions_and_classes(session, find):
    entries = svc.trainer_schedule(session, find.trainer("Daniel").trainer_id)
    assert {e.item_type for e in entries} == {"PT", "CLASS"}
    assert [e.start_time for e in entries] == sorted(e.start_time for e in entries)
    hiit = next(e for e in entries if e.title == "HIIT Blast")
    assert (hiit.participants, hiit.capacity) == (3, 3)


def test_schedule_view_hides_cancelled_bookings(session, find):
    daniel = find.trainer("Daniel")
    admin.cancel_class(session, find.admin().admin_id, find.group_class("Weekend Power").class_id)
    assert "Weekend Power" not in [e.title for e in svc.trainer_schedule(session, daniel.trainer_id)]
    assert "Weekend Power" in [e.title for e in svc.trainer_schedule(
        session, daniel.trainer_id, include_cancelled=True)]


def test_schedule_view_shows_fresh_counts(session, find):
    priya = find.trainer("Priya")
    yoga_before = next(e for e in svc.trainer_schedule(session, priya.trainer_id) if e.item_type == "CLASS")
    members.register_for_class(session, find.member("Felix").member_id,
                               find.group_class("Morning Yoga Flow").class_id)
    yoga_after = next(e for e in svc.trainer_schedule(session, priya.trainer_id) if e.item_type == "CLASS")
    assert yoga_after.participants == 4 and yoga_before is yoga_after


def test_view_is_read_only(session, find):
    entry = svc.trainer_schedule(session, find.trainer("Daniel").trainer_id)[0]
    entry.title = "hacked"
    with pytest.raises(TypeError, match="read-only"):
        session.flush()
    session.rollback()
