"""Declarative bases shared by every ORM class.

``Base`` owns the metadata for real tables: ``Base.metadata.create_all()``
builds every table, constraint and index from the entity classes, and the
DDL hooks in ``database_objects.py`` add the triggers and the view.

``ViewBase`` is a separate registry for classes mapped onto database VIEWs.
Its metadata is never passed to ``create_all()``, so SQLAlchemy never tries
to create a table for a view.
"""
from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

# Deterministic constraint names: error messages and the report can refer to
# a constraint by a predictable name instead of an auto-generated one.
NAMING_CONVENTION = {
    "pk": "pk_%(table_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "ix": "ix_%(table_name)s_%(column_0_name)s",
}


class Base(DeclarativeBase):
    """Base class for all entity classes (one class = one table)."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class ViewBase(DeclarativeBase):
    """Base class for read-only classes mapped to database VIEWs."""

    metadata = MetaData()
