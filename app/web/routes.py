"""Pages and form handlers. Each handler calls one service function."""
from __future__ import annotations

from datetime import date, datetime, time
from functools import wraps
from typing import Callable

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for

from app.errors import BusinessRuleError
from app.services import admin_service, member_service, trainer_service
from models import DAY_NAMES, GENDERS, Admin, GroupClass, Member, Trainer

bp = Blueprint("web", __name__)

ROLES = {
    "member": (Member, member_service.find_member_by_email),
    "trainer": (Trainer, trainer_service.find_trainer_by_email),
    "admin": (Admin, admin_service.find_admin_by_email),
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def parse_dt(value: str | None) -> datetime | None:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M") if value else None


def parse_time(value: str) -> time:
    return datetime.strptime(value, "%H:%M").time()


def parse_int(value: str | None) -> int | None:
    return int(value) if value not in (None, "") else None


def slot(start: datetime, end: datetime) -> str:
    return f"{start:%a %b %d, %H:%M}-{end:%H:%M}"


def attempt(action: Callable[[], str]) -> None:
    """Run one operation and flash its result; rule violations are shown, not raised."""
    try:
        flash(action(), "success")
    except BusinessRuleError as exc:
        flash(str(exc), "error")
    except (ValueError, TypeError):
        flash("Please fill in every required field in the right format.", "error")


def require_role(role: str):
    """Only a user logged in with this role can open the page."""
    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if session.get("role") != role:
                flash(f"Please log in as a {role} to open that page.", "error")
                return redirect(url_for("web.home"))
            model, _ = ROLES[role]
            g.user = g.db.get(model, session["user_id"])
            if g.user is None:
                session.clear()
                return redirect(url_for("web.home"))
            return view(*args, **kwargs)
        return wrapper
    return decorator


@bp.app_context_processor
def inject_helpers():
    return {"slot": slot, "DAY_NAMES": DAY_NAMES, "today": date.today(),
            "role": session.get("role"), "user_name": session.get("user_name")}


# ---------------------------------------------------------------------------
# Login, registration (operation 1), logout
# ---------------------------------------------------------------------------
@bp.get("/")
def home():
    if session.get("role"):
        return redirect(url_for(f"web.{session['role']}_dashboard"))
    return render_template("home.html")


@bp.post("/login")
def login_any():
    """Sign-in form with a role switch (Member / Trainer / Admin)."""
    return login(request.form.get("role", "member"))


@bp.post("/login/<role>")
def login(role: str):
    if role not in ROLES:
        return redirect(url_for("web.home"))
    _, finder = ROLES[role]
    user = finder(g.db, request.form.get("email", ""))
    if user is None:
        flash(f"No {role} account uses that email.", "error")
        return redirect(url_for("web.home"))
    session.update(role=role, user_id=getattr(user, f"{'admin' if role == 'admin' else role}_id"),
                   user_name=user.full_name)
    return redirect(url_for(f"web.{role}_dashboard"))


@bp.get("/logout")
def logout():
    session.clear()
    return redirect(url_for("web.home"))


@bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        f = request.form
        try:
            m = member_service.register_member(
                g.db, first_name=f.get("first_name", ""), last_name=f.get("last_name", ""),
                email=f.get("email", ""), date_of_birth=date.fromisoformat(f.get("date_of_birth", "")),
                gender=f.get("gender", ""), phone=f.get("phone"))
        except BusinessRuleError as exc:
            flash(str(exc), "error")
            return render_template("register.html", genders=GENDERS, form=f)
        except ValueError:
            flash("Please enter a valid date of birth.", "error")
            return render_template("register.html", genders=GENDERS, form=f)
        session.update(role="member", user_id=m.member_id, user_name=m.full_name)
        flash(f"Welcome, {m.full_name}! Your member ID is {m.member_id}.", "success")
        return redirect(url_for("web.member_dashboard"))
    return render_template("register.html", genders=GENDERS, form={})


# ---------------------------------------------------------------------------
# Member: operations 2, 3 and 4
# ---------------------------------------------------------------------------
@bp.get("/member")
@require_role("member")
def member_dashboard():
    mid = g.user.member_id
    enrolled = {c.class_id for c in member_service.my_classes(g.db, mid)}
    return render_template(
        "member.html",
        history=member_service.health_history(g.db, mid),
        sessions=member_service.upcoming_pt_sessions(g.db, mid),
        my_classes=member_service.my_classes(g.db, mid),
        open_classes=member_service.open_classes(g.db),
        enrolled=enrolled,
        trainers=member_service.list_trainers(g.db),
    )


@bp.post("/member/metrics")
@require_role("member")
def member_log_metric():
    f = request.form
    attempt(lambda: "Saved as entry #{}. Earlier entries are kept.".format(
        member_service.log_health_metric(
            g.db, g.user.member_id, weight_kg=f.get("weight_kg"), height_cm=f.get("height_cm"),
            heart_rate_bpm=f.get("heart_rate_bpm"), body_fat_pct=f.get("body_fat_pct")).entry_no))
    return redirect(url_for("web.member_dashboard", tab="health"))


@bp.post("/member/sessions")
@require_role("member")
def member_book():
    f = request.form

    def action():
        pt = member_service.book_pt_session(g.db, g.user.member_id, int(f["trainer_id"]),
                                            parse_dt(f["start"]), int(f["minutes"]))
        return f"Booked PT session #{pt.session_id} with {pt.trainer.full_name}, {slot(pt.start_time, pt.end_time)} in {pt.room.name}."
    attempt(action)
    return redirect(url_for("web.member_dashboard", tab="training"))


@bp.post("/member/sessions/<int:session_id>/reschedule")
@require_role("member")
def member_reschedule(session_id: int):
    f = request.form

    def action():
        pt = member_service.reschedule_pt_session(g.db, g.user.member_id, session_id,
                                                  parse_dt(f["start"]), parse_int(f.get("minutes")))
        return f"Session #{pt.session_id} moved to {slot(pt.start_time, pt.end_time)} in {pt.room.name}."
    attempt(action)
    return redirect(url_for("web.member_dashboard", tab="training"))


@bp.post("/member/sessions/<int:session_id>/cancel")
@require_role("member")
def member_cancel(session_id: int):
    attempt(lambda: f"Session #{member_service.cancel_pt_session(g.db, g.user.member_id, session_id).session_id} cancelled.")
    return redirect(url_for("web.member_dashboard", tab="training"))


@bp.post("/member/classes/<int:class_id>/register")
@require_role("member")
def member_register_class(class_id: int):
    attempt(lambda: f"Registered for '{member_service.register_for_class(g.db, g.user.member_id, class_id).group_class.name}'.")
    return redirect(url_for("web.member_dashboard", tab="classes"))


# ---------------------------------------------------------------------------
# Trainer: operations 5 and 6
# ---------------------------------------------------------------------------
@bp.get("/trainer")
@require_role("trainer")
def trainer_dashboard():
    tid = g.user.trainer_id
    return render_template("trainer.html",
                           windows=trainer_service.list_availability(g.db, tid),
                           schedule=trainer_service.trainer_schedule(g.db, tid))


@bp.post("/trainer/availability")
@require_role("trainer")
def trainer_add_window():
    f = request.form

    def action():
        weekly = f.get("kind") == "WEEKLY"
        w = trainer_service.add_availability(
            g.db, g.user.trainer_id, kind=f.get("kind", ""),
            start_time=parse_time(f["start_time"]), end_time=parse_time(f["end_time"]),
            day_of_week=parse_int(f.get("day_of_week")) if weekly else None,
            specific_date=None if weekly else date.fromisoformat(f["specific_date"]))
        return f"Added window #{w.availability_id}: {w.describe()}."
    attempt(action)
    return redirect(url_for("web.trainer_dashboard", tab="availability"))


@bp.post("/trainer/availability/<int:availability_id>/update")
@require_role("trainer")
def trainer_update_window(availability_id: int):
    f = request.form
    attempt(lambda: "Window #{} is now {}.".format(availability_id, trainer_service.update_availability(
        g.db, g.user.trainer_id, availability_id,
        start_time=parse_time(f["start_time"]), end_time=parse_time(f["end_time"])).describe()))
    return redirect(url_for("web.trainer_dashboard", tab="availability"))


@bp.post("/trainer/availability/<int:availability_id>/remove")
@require_role("trainer")
def trainer_remove_window(availability_id: int):
    def action():
        trainer_service.remove_availability(g.db, g.user.trainer_id, availability_id)
        return f"Window #{availability_id} removed."
    attempt(action)
    return redirect(url_for("web.trainer_dashboard", tab="availability"))


# ---------------------------------------------------------------------------
# Admin: operations 7 and 8
# ---------------------------------------------------------------------------
@bp.get("/admin")
@require_role("admin")
def admin_dashboard():
    bookings = admin_service.upcoming_bookings(g.db)
    return render_template("admin.html",
                           bookings=bookings,
                           classes=[b for b in bookings if isinstance(b, GroupClass)],
                           rooms=admin_service.list_rooms(g.db),
                           trainers=member_service.list_trainers(g.db))


@bp.post("/admin/room")
@require_role("admin")
def admin_reassign_room():
    f = request.form

    def action():
        b = admin_service.reassign_room(g.db, g.user.admin_id, item_type=f["item_type"],
                                        item_id=int(f["item_id"]), new_room_id=int(f["room_id"]))
        return f"{f['item_type']} #{f['item_id']} is now in {b.room.name} ({slot(b.start_time, b.end_time)})."
    attempt(action)
    return redirect(url_for("web.admin_dashboard", tab="bookings"))


@bp.post("/admin/classes")
@require_role("admin")
def admin_create_class():
    f = request.form

    def action():
        c = admin_service.create_class(
            g.db, g.user.admin_id, name=f.get("name", ""), trainer_id=int(f["trainer_id"]),
            room_id=int(f["room_id"]), start=parse_dt(f["start"]),
            duration_minutes=int(f["minutes"]), capacity=int(f["capacity"]))
        return f"Class #{c.class_id} '{c.name}' created: {slot(c.start_time, c.end_time)}, {c.room.name}."
    attempt(action)
    return redirect(url_for("web.admin_dashboard", tab="classes"))


@bp.post("/admin/classes/<int:class_id>/update")
@require_role("admin")
def admin_update_class(class_id: int):
    f = request.form

    def action():
        c = admin_service.update_class(
            g.db, g.user.admin_id, class_id, start=parse_dt(f.get("start")),
            duration_minutes=parse_int(f.get("minutes")), trainer_id=parse_int(f.get("trainer_id")),
            capacity=parse_int(f.get("capacity")))
        return f"Class #{c.class_id}: {slot(c.start_time, c.end_time)}, {c.trainer.full_name}, capacity {c.capacity}."
    attempt(action)
    return redirect(url_for("web.admin_dashboard", tab="classes"))


@bp.post("/admin/classes/<int:class_id>/cancel")
@require_role("admin")
def admin_cancel_class(class_id: int):
    attempt(lambda: f"Class '{admin_service.cancel_class(g.db, g.user.admin_id, class_id).name}' cancelled.")
    return redirect(url_for("web.admin_dashboard", tab="classes"))
