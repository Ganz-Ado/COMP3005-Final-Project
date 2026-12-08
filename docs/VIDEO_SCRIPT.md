# Demo video script (target 14:30, limit 15:00)

The structure follows section 6 of the project specification, in order. Lines in quotes are a suggested narration; say them in your own words.

## Before recording

1. Reset the data so the IDs below match: `python -m app.seed`
2. Open three windows: a terminal for the app (`python -m app --echo`), a second terminal with `psql fitness_club`, and your editor with `models/` and `app/services/` open.
3. Increase the terminal font size. Dates in the sample data are relative to today: "next Thursday" means the next Thursday after the day you ran the seed; copy the exact date from the lists the app prints.
4. Seeded IDs: members 1 Alice, 3 Chloe, 6 Felix · trainers 1 Marcus, 2 Priya, 3 Daniel · rooms 1 Studio A, 2 Studio B, 3 Studio C, 4 and 5 training rooms · classes 1 Morning Yoga Flow, 2 HIIT Blast (full), 3 Core Pilates, 4 Strength Circuit, 5 Weekend Power.

---

## 0:00 Introduction (20 s)

"This is my solo COMP 3005 project, a Health and Fitness Club Management System built with Python, SQLAlchemy as the ORM, and PostgreSQL. It has 8 entities, 9 relationships and 8 operations covering members, trainers and admins."

## 0:20 1. ER model (1 min 40 s) · show `docs/ERD.pdf` page 1

- Walk the entities: MEMBER, TRAINER, ADMIN, ROOM, TRAINER_AVAILABILITY, PT_SESSION, GROUP_CLASS, and the weak entity HEALTH_METRIC.
- Point out the notation: double rectangle and double diamond for the weak entity and LOGS; dashed underline on the partial key entry_no; double lines for total participation.
- "Availability is its own entity because a trainer has many windows that are edited one at a time and compared with each other for overlaps."
- "HEALTH_METRIC is weak: an entry is identified by its member plus entry_no, numbered per member, so history is never overwritten."
- "PT_SESSION is an entity, not a ternary relationship, because it is rescheduled, cancelled and moved by its own ID."
- "ENROLLS_IN is a many-to-many relationship with the attribute enrolled_at."
- Mention two assumptions from section 4 of the PDF: the system picks the PT room automatically; classes need a studio big enough for the class capacity.

## 2:00 2. ER to relational mapping (1 min 30 s) · ERD.pdf section 5, then the editor

- Show the mapping table: strong entities become tables, the weak entity gets the composite key (member_id, entry_no), each 1:N becomes a NOT NULL foreign key on the N side, and ENROLLS_IN becomes the `enrollment` table.
- Open `models/health_metric.py`: two `primary_key=True` columns and `ForeignKey(..., ondelete="CASCADE")`.
- Open `models/pt_session.py`: three foreign keys and `relationship(..., lazy="joined", innerjoin=True)`: "eager loading, because a session is always shown with its member, trainer and room."
- Open `models/member.py`: `health_metrics` is lazy (loaded only when needed); `classes` uses `secondary="enrollment"` for the many-to-many.
- Open `models/enrollment.py`: association object and the index `ix_enrollment_class_id`.

## 3:30 3. Database definition with the ORM (1 min 30 s)

- "I use the ORM, so there is no DDL.sql or DML.sql."
- Run `python -m app.seed --echo` and scroll to a generated `CREATE TABLE health_metric` showing the composite primary key, then to `CREATE TRIGGER` and `CREATE VIEW`.
- Open `models/database_objects.py`: "SQLAlchemy has no construct for triggers, so their DDL is attached to the metadata with `event.listen(..., 'after_create', ...)`; `create_all()` builds them together with the tables."
- Open `app/seed.py`: sample data inserted as Python objects; classes, sessions and registrations go through the real service functions.
- In psql: `\dt`, `\dv`, then `\d trainer_availability` (shows the CHECK constraints and the trigger).

## 5:00 4. Functionality (7 min 20 s, about 55 s per operation)

For each operation: say the role, show a success case, at least one failure case, then show the ORM code. Keep the `--echo` output visible to show the SQL the ORM generates.

### Operation 1 · Member · User Registration
- Main menu 2: Zoe / Park / zoe.park@example.com / 2000-05-01 / 2 → **Welcome, Zoe Park**.
- Again with `ALICE.MARTIN@example.com` → **already registered** (emails are compared in lower case).
- Code: `register_member` in `app/services/member_service.py` (validation, `select(Member.member_id).where(...)`, `session.add`, `flush`). "The UNIQUE constraint backs this up in the database."

### Operation 2 · Member · Health History
- Log in as `alice.martin@example.com`. Menu 2: three earlier entries.
- Menu 1: weight 69.5, heart rate 300 → **must be between 25 and 250**.
- Menu 1: weight 69.5, heart rate 61 → **entry #4**. Menu 2: entries 1 to 3 unchanged.
- Code: `log_health_metric`: locks the member row (`with_for_update=True`), computes the next `entry_no` with `func.max`, then `member.health_metrics.append(metric)`.

### Operation 3 · Member · PT Session Scheduling
- Log in as `chloe.gagnon@example.com`. Menu 3: trainer 2 (Priya), next Thursday 10:00, 60 → **booked in Training Room 1** (room chosen by the system).
- Menu 3: trainer 1 (Marcus), next Thursday 08:30 → **Trainer conflict** (Alice has Marcus at 08:00).
- Menu 3: trainer 2, next Thursday 18:00 → **not available** (Priya works 09:00 to 17:00).
- Menu 4: move the new session to 11:00 → OK (it may overlap its own old slot).
- Code: `book_pt_session`, then `scheduling.py`: `trainer_is_available`, `overlaps()` and `_pick_training_room`.

### Operation 4 · Member · Group Class Registration
- Log in as `felix.nguyen@example.com`. Menu 7: register for class 1 → OK.
- Menu 7: class 2 (HIIT Blast) → **full (3/3)**. Class 1 again → **already registered**.
- In psql: `INSERT INTO enrollment (member_id, class_id) VALUES (6, 2);` → **Class #2 is full**: "the trigger enforces capacity even without the app."
- Code: `register_for_class` (locks the class row, counts registrations, checks time conflicts) and `fn_enrollment_capacity` in `database_objects.py`.

### Operation 5 · Trainer · Set Availability
- Log in as `priya.nair@fitclub.ca`. Menu 1: Monday to Friday 09:00 to 17:00.
- Menu 2: W, day 6, 09:00 to 12:00 → **Every Saturday** added.
- Menu 2: W, day 1, 16:00 to 18:00 → **Rejected by database trigger: overlaps window #8**.
- Menu 4: remove window 8 → **rejected**: Morning Yoga Flow would fall outside her availability.
- Code: `add_availability` (`trainer.availabilities.append(window)`, `flush` fires the trigger) and `fn_availability_no_overlap`.

### Operation 6 · Trainer · Schedule View
- Still Priya, menu 5: Chloe's PT session, Morning Yoga Flow now **4/15** (Felix joined), Dev's PT session, merged and sorted.
- Show in `--echo` that the query is `SELECT ... FROM v_trainer_schedule`.
- Code: the view SQL in `database_objects.py`, the read-only class `TrainerScheduleEntry`, and `trainer_schedule` in `trainer_service.py`.
- Edge case: log in as `marcus.reid@fitclub.ca`, menu 5: last week's completed session is in the database but not listed (only upcoming, scheduled bookings).

### Operation 7 · Admin · Room Booking
- Log in as `avery.brooks@fitclub.ca`. Menu 1: all upcoming bookings.
- Menu 2: CLASS, 3 (Core Pilates), room 2 → **now in Studio B**, same time and trainer.
- Menu 2: CLASS, 1 (Morning Yoga Flow, capacity 15), room 3 → **Studio C holds 8**.
- Menu 2: PT, 6, room 1 → **PT sessions need a training room**.
- Code: `reassign_room` in `admin_service.py` and `room_conflict` (ignores the booking being moved).

### Operation 8 · Admin · Class Management
- Menu 3: "Evening Mobility", trainer 2, room 3, next Thursday 15:00, 60, capacity 8 → **created**.
- Menu 3: "Lunch Lift", trainer 1, room 1, next Monday 09:00, 60, capacity 10 → **Studio A is already booked**.
- Menu 4: class 2, capacity 2 → **3 members are already registered**.
- Menu 5: cancel class 5 → **cancelled** (it disappears from Daniel's schedule).
- Code: `create_class` and `update_class` (checks trainer availability, room, capacity and registered members' conflicts).

## 12:20 5. Code structure (1 min)

- Show the folder tree from the README: `models/` (one class per table), `app/services/` (one module per role plus shared `scheduling.py`), `app/db.py` (engine and sessions from `DATABASE_URL`), `app/errors.py` (`unit_of_work`: commit or roll back, database errors translated to messages), `app/cli.py`.

## 13:20 6. Interface and user flow (1 min)

- Main menu: member login, registration, trainer login, admin login.
- Log in as a member with `priya.nair@fitclub.ca` → **No account with that email for this role**: "each role logs in against its own table and only sees its own menu."
- Briefly show the three menus side by side.

## 14:20 Wrap-up (30 s)

- Run `pytest -q` → 88 passed. "Every operation has success and failure tests against PostgreSQL."
- "Thanks for watching."
