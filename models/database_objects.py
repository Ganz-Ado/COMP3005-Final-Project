"""Triggers and the view, created by the ORM together with the tables.

SQLAlchemy has no Python construct for PL/pgSQL triggers or views, so their
DDL is attached to the ORM's metadata events: whenever
``Base.metadata.create_all()`` creates the tables, these statements run right
after; ``drop_all()`` removes them. Nothing has to be run by hand in psql.

Custom SQLSTATE codes let the application recognise each rule violation:
    FC001  overlapping availability window
    FC002  class is full
    FC003  class is not open for registration
    FC004  class does not fit its room or its registrations
"""
from sqlalchemy import DDL, event

from .base import Base
from .enrollment import Enrollment
from .group_class import GroupClass
from .trainer_availability import TrainerAvailability

# --------------------------------------------------------------------------
# TRIGGER 1: no overlapping availability windows for the same trainer.
# Two windows clash when their times overlap on the same day, comparing
# weekly slots by weekday and one-off windows by date (a one-off date also
# clashes with the weekly slot for that weekday).
# --------------------------------------------------------------------------
AVAILABILITY_FUNCTION = DDL("""
CREATE OR REPLACE FUNCTION fn_availability_no_overlap() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    new_dow  smallint;
    clash_id integer;
BEGIN
    -- Serialise concurrent edits of the same trainer's availability.
    PERFORM pg_advisory_xact_lock(NEW.trainer_id);

    new_dow := CASE WHEN NEW.kind = 'WEEKLY' THEN NEW.day_of_week
                    ELSE CAST(EXTRACT(ISODOW FROM NEW.specific_date) AS smallint) END;

    SELECT a.availability_id INTO clash_id
    FROM trainer_availability AS a
    WHERE a.trainer_id = NEW.trainer_id
      AND a.availability_id <> NEW.availability_id
      AND a.start_time < NEW.end_time          -- time ranges overlap
      AND NEW.start_time < a.end_time
      AND (
            -- existing weekly slot on the same weekday
            (a.kind = 'WEEKLY' AND a.day_of_week = new_dow)
            -- two one-off windows on the same date
         OR (a.kind = 'ONE_OFF' AND NEW.kind = 'ONE_OFF'
             AND a.specific_date = NEW.specific_date)
            -- new weekly slot vs an upcoming one-off on that weekday
         OR (a.kind = 'ONE_OFF' AND NEW.kind = 'WEEKLY'
             AND a.specific_date >= CURRENT_DATE
             AND EXTRACT(ISODOW FROM a.specific_date) = NEW.day_of_week)
          )
    LIMIT 1;

    IF clash_id IS NOT NULL THEN
        RAISE EXCEPTION USING
            ERRCODE = 'FC001',
            MESSAGE = 'Availability overlaps existing window #' || clash_id
                      || ' for this trainer';
    END IF;
    RETURN NEW;
END;
$$
""")

AVAILABILITY_TRIGGER = DDL("""
CREATE TRIGGER trg_availability_no_overlap
BEFORE INSERT OR UPDATE ON trainer_availability
FOR EACH ROW EXECUTE FUNCTION fn_availability_no_overlap()
""")

# --------------------------------------------------------------------------
# TRIGGER 2: capacity guard on enrollment. The application checks capacity
# first (to show a friendly message); this trigger is the last line of
# defence, so even a direct INSERT in psql cannot overfill a class.
# --------------------------------------------------------------------------
CAPACITY_FUNCTION = DDL("""
CREATE OR REPLACE FUNCTION fn_enrollment_capacity() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    cls_capacity smallint;
    cls_status   varchar;
    taken        integer;
BEGIN
    -- Lock the class row so two registrations cannot both take the last spot.
    SELECT capacity, status INTO cls_capacity, cls_status
    FROM group_class WHERE class_id = NEW.class_id
    FOR UPDATE;

    IF cls_status IS DISTINCT FROM 'SCHEDULED' AND cls_status IS NOT NULL THEN
        RAISE EXCEPTION USING
            ERRCODE = 'FC003',
            MESSAGE = 'Class #' || NEW.class_id || ' is not open for registration';
    END IF;

    SELECT count(*) INTO taken FROM enrollment WHERE class_id = NEW.class_id;
    IF taken >= cls_capacity THEN
        RAISE EXCEPTION USING
            ERRCODE = 'FC002',
            MESSAGE = 'Class #' || NEW.class_id || ' is full ('
                      || taken || '/' || cls_capacity || ')';
    END IF;
    RETURN NEW;
END;
$$
""")

CAPACITY_TRIGGER = DDL("""
CREATE TRIGGER trg_enrollment_capacity
BEFORE INSERT ON enrollment
FOR EACH ROW EXECUTE FUNCTION fn_enrollment_capacity()
""")

# --------------------------------------------------------------------------
# TRIGGER 3: a group class must always fit its room and its registrations.
# Runs on INSERT and on any UPDATE of capacity or room_id, so neither Class
# Management, Room Booking nor a direct UPDATE in psql can leave a class in a
# non-studio room, in a studio too small for it, or with a capacity below
# the number of members already registered.
# --------------------------------------------------------------------------
CLASS_FIT_FUNCTION = DDL("""
CREATE OR REPLACE FUNCTION fn_group_class_fits() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    r_type     varchar;
    r_capacity smallint;
    taken      integer;
BEGIN
    SELECT room_type, capacity INTO r_type, r_capacity
    FROM room WHERE room_id = NEW.room_id;

    IF r_type IS DISTINCT FROM 'STUDIO' AND r_type IS NOT NULL THEN
        RAISE EXCEPTION USING
            ERRCODE = 'FC004',
            MESSAGE = 'Group classes need a studio (room #' || NEW.room_id || ' is not one)';
    END IF;
    IF NEW.capacity > r_capacity THEN
        RAISE EXCEPTION USING
            ERRCODE = 'FC004',
            MESSAGE = 'Class capacity ' || NEW.capacity || ' exceeds room capacity ' || r_capacity;
    END IF;

    IF TG_OP = 'UPDATE' THEN
        SELECT count(*) INTO taken FROM enrollment WHERE class_id = NEW.class_id;
        IF NEW.capacity < taken THEN
            RAISE EXCEPTION USING
                ERRCODE = 'FC004',
                MESSAGE = 'Class capacity ' || NEW.capacity || ' is below its '
                          || taken || ' registrations';
        END IF;
    END IF;
    RETURN NEW;
END;
$$
""")

CLASS_FIT_TRIGGER = DDL("""
CREATE TRIGGER trg_group_class_fits
BEFORE INSERT OR UPDATE OF capacity, room_id ON group_class
FOR EACH ROW EXECUTE FUNCTION fn_group_class_fits()
""")

# --------------------------------------------------------------------------
# VIEW: one schedule per trainer, merging PT sessions and group classes.
# Mapped to the read-only ORM class TrainerScheduleEntry.
# --------------------------------------------------------------------------
TRAINER_SCHEDULE_VIEW = DDL("""
CREATE OR REPLACE VIEW v_trainer_schedule AS
SELECT CAST('PT' AS varchar(5))                       AS item_type,
       s.session_id                                   AS item_id,
       s.trainer_id,
       s.start_time,
       s.end_time,
       r.name                                         AS room_name,
       'PT with ' || m.first_name || ' ' || m.last_name AS title,
       1                                              AS participants,
       1                                              AS capacity,
       s.status
FROM pt_session AS s
JOIN room   AS r ON r.room_id   = s.room_id
JOIN member AS m ON m.member_id = s.member_id
UNION ALL
SELECT CAST('CLASS' AS varchar(5)),
       c.class_id,
       c.trainer_id,
       c.start_time,
       c.end_time,
       r.name,
       c.name,
       CAST((SELECT count(*) FROM enrollment AS e WHERE e.class_id = c.class_id) AS integer),
       c.capacity,
       c.status
FROM group_class AS c
JOIN room AS r ON r.room_id = c.room_id
""")

# Run the DDL right after the tables they depend on are created.
event.listen(TrainerAvailability.__table__, "after_create", AVAILABILITY_FUNCTION)
event.listen(TrainerAvailability.__table__, "after_create", AVAILABILITY_TRIGGER)
event.listen(Enrollment.__table__, "after_create", CAPACITY_FUNCTION)
event.listen(Enrollment.__table__, "after_create", CAPACITY_TRIGGER)
event.listen(GroupClass.__table__, "after_create", CLASS_FIT_FUNCTION)
event.listen(GroupClass.__table__, "after_create", CLASS_FIT_TRIGGER)
event.listen(Base.metadata, "after_create", TRAINER_SCHEDULE_VIEW)

# Clean-up for drop_all(): the view must go before its tables; triggers are
# dropped with their tables, and the functions are removed afterwards.
event.listen(Base.metadata, "before_drop", DDL("DROP VIEW IF EXISTS v_trainer_schedule"))
event.listen(Base.metadata, "after_drop", DDL("DROP FUNCTION IF EXISTS fn_availability_no_overlap()"))
event.listen(Base.metadata, "after_drop", DDL("DROP FUNCTION IF EXISTS fn_enrollment_capacity()"))
event.listen(Base.metadata, "after_drop", DDL("DROP FUNCTION IF EXISTS fn_group_class_fits()"))
