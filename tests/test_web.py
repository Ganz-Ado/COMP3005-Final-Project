"""Web interface: every page renders, roles are separated, and each operation works from the browser."""
import html

import pytest

from app import db
from app.web import create_app
from tests.conftest import TEST_URL
from tests.helpers import MON, SAT, THU, upcoming


def _text(response):
    return html.unescape(response.get_data(as_text=True))


@pytest.fixture()
def client(session):
    db.init_engine(TEST_URL)
    app = create_app({"TESTING": True, "SECRET_KEY": "test"})
    with app.test_client() as c:
        yield c


def login(client, role, email):
    return client.post(f"/login/{role}", data={"email": email}, follow_redirects=True)


def fmt(dt):
    return dt.strftime("%Y-%m-%dT%H:%M")


def test_home_page_lists_the_three_roles(client):
    page = _text(client.get("/"))
    assert "Sign In" in page and all(f'value="{r}"' in page for r in ("member", "trainer", "admin"))


def test_unknown_email_and_wrong_role_are_refused(client):
    assert "No member account uses that email" in _text(login(client, "member", "priya.nair@fitclub.ca"))
    login(client, "member", "alice.martin@example.com")
    page = _text(client.get("/admin", follow_redirects=True))
    assert "Please log in as a admin" in page


def test_register_then_land_on_member_dashboard(client):
    page = client.post("/register", data={"first_name": "Zoe", "last_name": "Park", "email": "zoe.park@example.com",
                                          "date_of_birth": "2000-05-01", "gender": "Female"},
                       follow_redirects=True).text
    assert "Welcome, Zoe Park" in page and "Book a Session" in page
    dup = client.post("/register", data={"first_name": "A", "last_name": "M", "email": "ALICE.MARTIN@example.com",
                                         "date_of_birth": "1995-04-12", "gender": "Female"}).text
    assert "already registered" in dup


def test_member_operations(client):
    login(client, "member", "alice.martin@example.com")
    page = _text(client.get("/member"))
    assert "Log Measurement" in page and "Up Next" in page
    bad = client.post("/member/metrics", data={"weight_kg": "69.5", "heart_rate_bpm": "300"}, follow_redirects=True)
    assert "between 25 and 250" in _text(bad)
    ok = client.post("/member/metrics", data={"weight_kg": "69.5", "heart_rate_bpm": "61"}, follow_redirects=True)
    assert "Saved as entry #4" in _text(ok)

    login(client, "member", "chloe.gagnon@example.com")
    booked = client.post("/member/sessions", data={"trainer_id": "2", "start": fmt(upcoming(THU, 10)), "minutes": "60"},
                         follow_redirects=True).text
    assert "Booked PT session #7" in booked and "Training Room 1" in booked
    clash = client.post("/member/sessions", data={"trainer_id": "1", "start": fmt(upcoming(THU, 8, 30)), "minutes": "60"},
                        follow_redirects=True).text
    assert "Trainer conflict" in clash
    moved = client.post("/member/sessions/7/reschedule", data={"start": fmt(upcoming(THU, 11)), "minutes": ""},
                        follow_redirects=True).text
    assert "moved to" in moved

    login(client, "member", "felix.nguyen@example.com")
    assert "Registered for 'Morning Yoga Flow'" in _text(client.post("/member/classes/1/register", follow_redirects=True))
    assert "is full (3/3)" in _text(client.post("/member/classes/2/register", follow_redirects=True))


def test_trainer_operations(client):
    login(client, "trainer", "priya.nair@fitclub.ca")
    page = _text(client.get("/trainer"))
    assert "v_trainer_schedule" in page and "Morning Yoga Flow" in page
    ok = client.post("/trainer/availability", data={"kind": "WEEKLY", "day_of_week": str(SAT),
                                                    "start_time": "09:00", "end_time": "12:00"}, follow_redirects=True)
    assert "Every Saturday 09:00-12:00" in _text(ok)
    clash = client.post("/trainer/availability", data={"kind": "WEEKLY", "day_of_week": str(MON),
                                                       "start_time": "16:00", "end_time": "18:00"}, follow_redirects=True)
    assert "Rejected by database trigger" in _text(clash)
    assert "Morning Yoga Flow" in _text(client.post("/trainer/availability/8/remove", follow_redirects=True))


def test_admin_operations(client):
    login(client, "admin", "avery.brooks@fitclub.ca")
    page = _text(client.get("/admin"))
    assert "Move Booking" in page and "Timetable" in page
    moved = client.post("/admin/room", data={"item_type": "CLASS", "item_id": "3", "room_id": "2"}, follow_redirects=True)
    assert "now in Studio B" in _text(moved)
    small = client.post("/admin/room", data={"item_type": "CLASS", "item_id": "1", "room_id": "3"}, follow_redirects=True)
    assert "Studio C holds 8" in _text(small)
    created = client.post("/admin/classes", data={"name": "Evening Mobility", "trainer_id": "2", "room_id": "3",
                                                  "start": fmt(upcoming(THU, 15)), "minutes": "60", "capacity": "8"},
                          follow_redirects=True)
    assert "'Evening Mobility' created" in _text(created)
    low = client.post("/admin/classes/2/update", data={"capacity": "2"}, follow_redirects=True)
    assert "3 members are already registered" in _text(low)
    assert "cancelled" in _text(client.post("/admin/classes/5/cancel", follow_redirects=True))


def test_missing_fields_show_a_message(client):
    login(client, "member", "chloe.gagnon@example.com")
    page = client.post("/member/sessions", data={"trainer_id": "2", "start": "", "minutes": "60"},
                       follow_redirects=True).text
    assert "Please fill in every required field" in page


def test_role_switch_sign_in_and_actions_return_to_their_tab(client):
    page = _text(client.post("/login", data={"role": "trainer", "email": "priya.nair@fitclub.ca"}, follow_redirects=True))
    assert "Add Hours" in page
    resp = client.post("/trainer/availability", data={"kind": "WEEKLY", "day_of_week": "6",
                                                      "start_time": "09:00", "end_time": "12:00"})
    assert resp.status_code == 302 and resp.headers["Location"].endswith("/trainer?tab=availability")
