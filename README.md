# Health and Fitness Club Management System

COMP 3005 (Fall 2026) final project · Solo · ORM approach (Python, SQLAlchemy 2, PostgreSQL)
Author: Adonay Ganzasabwa (101210236)

**Demo video (Google Drive):** [https://drive.google.com/file/d/1Y-ILWz3Pt0FTK055ENYSnBPbn5g0i86c/view?usp=drive_link](https://drive.google.com/file/d/1Y-ILWz3Pt0FTK055ENYSnBPbn5g0i86c/view?usp=drive_link)

A role-based application for a fitness club, with a web interface and a command-line interface. Members register, log health metrics, book PT sessions and register for group classes; trainers manage their availability and see their schedule; admins move bookings between rooms and manage the class schedule. Every table, constraint, index, trigger and the view are created from the SQLAlchemy entity classes, so there is no `DDL.sql` or `DML.sql`.

| Solo requirement | Minimum | Delivered |
|---|---|---|
| ER entities / relationships | 6 / 5 | 8 / 9 |
| Operations (all 3 roles) | 8 | 8 (4 member, 2 trainer, 2 admin) |
| View, trigger, index | 1 each | 1 view, 3 triggers, 7 indexes |

## Requirements

- Python 3.10 or newer
- PostgreSQL 14 or newer (a local server and a user that can create tables)

## Setup and run

```bash
# 1. Create an empty database (or in psql: CREATE DATABASE fitness_club;)
createdb fitness_club

# 2. Install the Python packages (a virtual environment is recommended)
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 3. Tell the app how to connect (default: postgres:postgres@localhost:5432/fitness_club)
export DATABASE_URL="postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/fitness_club"
#   Windows PowerShell: $env:DATABASE_URL="postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/fitness_club"

# 4. Build the schema and load sample data (drops and recreates everything)
python -m app.seed                 # add --echo to see the generated CREATE TABLE statements

# 5. Start the web interface, then open http://127.0.0.1:5000
python -m app.web                  # add --echo to print every SQL statement the ORM runs

#    or the command-line interface
python -m app                      # also accepts --echo
```

Sample dates are relative to the day you run the seed script, so the upcoming bookings are always in the future. Run it again any time to reset the data.

## Sample logins (log in with the email; passwords are not part of this project)

| Role | Emails |
|---|---|
| Member | alice.martin@example.com, brian.tremblay@example.com, chloe.gagnon@example.com, dev.sharma@example.com, emma.wilson@example.com, felix.nguyen@example.com |
| Trainer | marcus.reid@fitclub.ca, priya.nair@fitclub.ca, daniel.okafor@fitclub.ca, elena.rossi@fitclub.ca |
| Admin | avery.brooks@fitclub.ca, jordan.lee@fitclub.ca, sam.patel@fitclub.ca |

## Operations

| Role | Operation | CLI menu (web: the same role's dashboard) |
|---|---|---|
| Member | 1. User Registration | Main menu, option 2 |
| Member | 2. Health History (append-only, time-stamped) | Member menu 1 and 2 |
| Member | 3. PT Session Scheduling (book, reschedule, cancel) | Member menu 3 to 6 |
| Member | 4. Group Class Registration | Member menu 7 and 8 |
| Trainer | 5. Set Availability (weekly or one-off, no overlaps) | Trainer menu 1 to 4 |
| Trainer | 6. Schedule View (reads the view `v_trainer_schedule`) | Trainer menu 5 |
| Admin | 7. Room Booking (move a booking to another room) | Admin menu 1, 2 and 6 |
| Admin | 8. Class Management (create, update, cancel) | Admin menu 3 to 5 |

## Tests

The tests run against a separate, empty PostgreSQL database and rebuild it for every test.

```bash
createdb fitness_club_test
export TEST_DATABASE_URL="postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/fitness_club_test"
pytest                             # 89 tests
```

## Project structure

```text
models/        ORM entity classes, one file per entity; triggers and view DDL (database_objects.py)
app/           Application: db.py (connection), errors.py, services/ (operations), seed.py, cli.py, web/ (Flask GUI)
tests/         pytest suite: success and failure cases for every operation, schema checks
docs/          ERD.pdf (the project report: ER diagram, mapping, normalization, ORM section, video link), VIDEO_SCRIPT.md, diagrams/
```

Key files: `app/db.py` creates the engine and session factory; `models/database_objects.py` attaches the triggers and the view to `Base.metadata.create_all()`; `app/services/scheduling.py` holds the shared overlap, availability and conflict rules.

## AI use disclosure

Parts of this project's source code, sample data and documentation were produced with the help of an AI assistant (Claude, by Anthropic), then reviewed, tested and explained by the author, as allowed by the course when disclosed.
