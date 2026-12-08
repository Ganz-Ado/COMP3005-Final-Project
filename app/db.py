"""Database connection: one Engine and a Session factory for the whole app.

Configure the connection with the DATABASE_URL environment variable, e.g.
    postgresql+psycopg://postgres:secret@localhost:5432/fitness_club
Set SQL_ECHO=1 (or run the CLI with --echo) to print every SQL statement the
ORM generates; useful for showing the backend logic in the demo video.
"""
from __future__ import annotations

import os

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

DEFAULT_URL = "postgresql+psycopg://postgres:postgres@localhost:5432/fitness_club"

# expire_on_commit=False keeps loaded objects usable after each commit,
# so the CLI can print the result of an operation after it is saved.
SessionLocal = sessionmaker(expire_on_commit=False)

_engine: Engine | None = None


def database_url() -> str:
    return os.environ.get("DATABASE_URL", DEFAULT_URL)


def init_engine(url: str | None = None, echo: bool | None = None) -> Engine:
    """Create the engine once and bind the session factory to it."""
    global _engine
    if echo is None:
        echo = os.environ.get("SQL_ECHO") == "1"
    _engine = create_engine(url or database_url(), echo=echo)
    SessionLocal.configure(bind=_engine)
    return _engine


def get_engine() -> Engine:
    return _engine or init_engine()


def new_session() -> Session:
    get_engine()
    return SessionLocal()
