"""Business-rule errors and translation of database errors into them."""
from __future__ import annotations

import functools
from typing import Callable, TypeVar

from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

T = TypeVar("T")


class BusinessRuleError(Exception):
    """A request that breaks a club rule. Shown to the user; not a crash."""


# Friendly wording for constraint names (see the naming convention in models/base.py).
CONSTRAINT_MESSAGES = {
    "uq_member_email": "That email is already registered.",
    "uq_trainer_email": "That email already belongs to a trainer.",
    "uq_room_name": "A room with that name already exists.",
    "pk_enrollment": "The member is already registered for this class.",
    "ck_health_metric_at_least_one_value": "Enter at least one health metric.",
    "ck_pt_session_duration_range": "PT sessions must last between 30 minutes and 2 hours.",
    "ck_group_class_duration_range": "Classes must last between 30 minutes and 3 hours.",
}

# SQLSTATE codes raised by our triggers (models/database_objects.py).
TRIGGER_CODES = {"FC001", "FC002", "FC003", "FC004"}


def translate_db_error(exc: DBAPIError) -> BusinessRuleError | None:
    """Turn a rule violation reported by PostgreSQL into a BusinessRuleError.

    Returns None for unexpected errors so they are re-raised unchanged.
    """
    orig = exc.orig
    sqlstate = getattr(orig, "sqlstate", None)
    diag = getattr(orig, "diag", None)
    message = getattr(diag, "message_primary", None) or str(orig)
    constraint = getattr(diag, "constraint_name", None)

    if sqlstate in TRIGGER_CODES:
        return BusinessRuleError(f"Rejected by database trigger: {message}.")
    if sqlstate and sqlstate.startswith("23"):  # integrity constraint violation
        if constraint in CONSTRAINT_MESSAGES:
            return BusinessRuleError(CONSTRAINT_MESSAGES[constraint])
        return BusinessRuleError(f"Rejected by database constraint {constraint or ''}: {message}.")
    return None


def unit_of_work(func: Callable[..., T]) -> Callable[..., T]:
    """Run a service function as one transaction.

    Commits when the function returns; rolls back (releasing any row locks)
    when it raises. Database rule violations become BusinessRuleError.
    """

    @functools.wraps(func)
    def wrapper(session: Session, *args, **kwargs) -> T:
        try:
            result = func(session, *args, **kwargs)
            session.commit()
            return result
        except BusinessRuleError:
            session.rollback()
            raise
        except DBAPIError as exc:
            session.rollback()
            friendly = translate_db_error(exc)
            if friendly is None:
                raise
            raise friendly from exc
        except Exception:
            session.rollback()
            raise

    return wrapper
