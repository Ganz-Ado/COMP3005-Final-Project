"""Test fixtures: every test gets a freshly built and seeded PostgreSQL schema.

Set TEST_DATABASE_URL to point at an empty database used only for tests.
"""
from __future__ import annotations

import os

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.seed import populate, reset_schema
from models import Admin, GroupClass, Member, Room, Trainer

TEST_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/fitness_club_test"
)


@pytest.fixture(scope="session")
def engine():
    eng = create_engine(TEST_URL)
    yield eng
    eng.dispose()


@pytest.fixture()
def session(engine):
    reset_schema(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as s:
        populate(s)
        yield s


class Lookup:
    """Find seeded rows by their natural identifiers."""

    def __init__(self, session):
        self.s = session

    def member(self, first_name):
        return self.s.scalar(select(Member).where(Member.first_name == first_name))

    def trainer(self, first_name):
        return self.s.scalar(select(Trainer).where(Trainer.first_name == first_name))

    def room(self, name):
        return self.s.scalar(select(Room).where(Room.name == name))

    def group_class(self, name):
        return self.s.scalar(select(GroupClass).where(GroupClass.name == name))

    def admin(self):
        return self.s.scalar(select(Admin).order_by(Admin.admin_id))


@pytest.fixture()
def find(session):
    return Lookup(session)

