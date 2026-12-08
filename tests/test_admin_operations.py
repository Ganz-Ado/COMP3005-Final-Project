"""Admin operations: Room Booking and Class Management."""
import pytest

from app.errors import BusinessRuleError
from app.services import admin_service as svc
from app.services import member_service as members
from app.services import trainer_service as trainers
from tests.helpers import MON, SAT, THU, TUE, upcoming


# ---- 7. Room Booking ------------------------------------------------------------
def test_move_class_to_another_studio(session, find):
    pilates = find.group_class("Core Pilates")
    start, trainer = pilates.start_time, pilates.trainer_id
    moved = svc.reassign_room(session, find.admin().admin_id, item_type="CLASS",
                              item_id=pilates.class_id, new_room_id=find.room("Studio B").room_id)
    assert moved.room.name == "Studio B"
    assert (moved.start_time, moved.trainer_id) == (start, trainer)  # only the room changed


def test_move_class_to_a_studio_that_is_too_small(session, find):
    with pytest.raises(BusinessRuleError, match="does not fit"):
        svc.reassign_room(session, find.admin().admin_id, item_type="CLASS",
                          item_id=find.group_class("Morning Yoga Flow").class_id,
                          new_room_id=find.room("Studio C").room_id)


def test_move_class_to_a_training_room(session, find):
    with pytest.raises(BusinessRuleError, match="need a studio"):
        svc.reassign_room(session, find.admin().admin_id, item_type="CLASS",
                          item_id=find.group_class("Core Pilates").class_id,
                          new_room_id=find.room("Training Room 1").room_id)


def test_move_pt_session_to_a_busy_room(session, find):
    # Felix's PT (Thursday 13:00) is in Training Room 1; fill Training Room 2 at the same time.
    other = members.book_pt_session(session, find.member("Chloe").member_id,
                                    find.trainer("Priya").trainer_id, upcoming(THU, 13), 60)
    felix_pt = members.upcoming_pt_sessions(session, find.member("Felix").member_id)[0]
    with pytest.raises(BusinessRuleError, match="already booked"):
        svc.reassign_room(session, find.admin().admin_id, item_type="PT",
                          item_id=felix_pt.session_id, new_room_id=other.room_id)


def test_move_pt_session_to_a_studio(session, find):
    pt = members.upcoming_pt_sessions(session, find.member("Alice").member_id)[0]
    with pytest.raises(BusinessRuleError, match="need a training room"):
        svc.reassign_room(session, find.admin().admin_id, item_type="PT",
                          item_id=pt.session_id, new_room_id=find.room("Studio A").room_id)


def test_move_pt_session_to_a_free_training_room(session, find):
    pt = members.upcoming_pt_sessions(session, find.member("Alice").member_id)[0]
    moved = svc.reassign_room(session, find.admin().admin_id, item_type="PT",
                              item_id=pt.session_id, new_room_id=find.room("Training Room 2").room_id)
    assert moved.room.name == "Training Room 2"


def test_move_to_the_same_room(session, find):
    yoga = find.group_class("Morning Yoga Flow")
    with pytest.raises(BusinessRuleError, match="already in"):
        svc.reassign_room(session, find.admin().admin_id, item_type="CLASS",
                          item_id=yoga.class_id, new_room_id=yoga.room_id)


def test_only_admins_can_book_rooms(session, find):
    with pytest.raises(BusinessRuleError, match="administrative staff"):
        svc.reassign_room(session, 999, item_type="CLASS",
                          item_id=find.group_class("Core Pilates").class_id,
                          new_room_id=find.room("Studio B").room_id)


# ---- 8. Class Management ------------------------------------------------------------
def create(session, find, **overrides):
    fields = dict(name="Evening Mobility", trainer_id=find.trainer("Priya").trainer_id,
                  room_id=find.room("Studio C").room_id, start=upcoming(THU, 15),
                  duration_minutes=60, capacity=8)
    fields.update(overrides)
    return svc.create_class(session, find.admin().admin_id, **fields)


def test_create_class(session, find):
    gc = create(session, find)
    assert (gc.status, gc.room.name, gc.created_by.first_name) == ("SCHEDULED", "Studio C", "Avery")
    assert any(e.item_id == gc.class_id for e in trainers.trainer_schedule(
        session, find.trainer("Priya").trainer_id))


def test_create_class_when_trainer_unavailable(session, find):
    with pytest.raises(BusinessRuleError, match="not available"):
        create(session, find, start=upcoming(SAT, 10))


def test_create_class_when_trainer_busy(session, find):
    # Daniel has a PT session with Felix on Thursday 13:00.
    with pytest.raises(BusinessRuleError, match="Trainer conflict"):
        create(session, find, trainer_id=find.trainer("Daniel").trainer_id, start=upcoming(THU, 13))


def test_create_class_in_a_booked_room(session, find):
    with pytest.raises(BusinessRuleError, match="Studio A is already booked"):
        create(session, find, trainer_id=find.trainer("Marcus").trainer_id,
               room_id=find.room("Studio A").room_id, start=upcoming(MON, 9), capacity=10)


@pytest.mark.parametrize("room, capacity, message", [
    ("Studio C", 10, "does not fit"),
    ("Training Room 1", 2, "need a studio"),
])
def test_create_class_room_rules(session, find, room, capacity, message):
    with pytest.raises(BusinessRuleError, match=message):
        create(session, find, room_id=find.room(room).room_id, capacity=capacity)


def test_update_class_time_and_capacity(session, find):
    strength = find.group_class("Strength Circuit")
    updated = svc.update_class(session, find.admin().admin_id, strength.class_id,
                               start=upcoming(MON, 17), capacity=15)
    assert (updated.start_time, updated.capacity) == (upcoming(MON, 17), 15)


def test_capacity_cannot_drop_below_registrations(session, find):
    with pytest.raises(BusinessRuleError, match="3 members are already registered"):
        svc.update_class(session, find.admin().admin_id,
                         find.group_class("HIIT Blast").class_id, capacity=2)


def test_new_time_must_suit_registered_members(session, find):
    # Dev (registered in Strength Circuit) has PT on Tuesday 10:00.
    with pytest.raises(BusinessRuleError, match="Dev Sharma"):
        svc.update_class(session, find.admin().admin_id,
                         find.group_class("Strength Circuit").class_id, start=upcoming(TUE, 10))


def test_cancel_class(session, find):
    gc = svc.cancel_class(session, find.admin().admin_id, find.group_class("Weekend Power").class_id)
    assert gc.status == "CANCELLED"
    with pytest.raises(BusinessRuleError, match="already cancelled"):
        svc.cancel_class(session, find.admin().admin_id, gc.class_id)
