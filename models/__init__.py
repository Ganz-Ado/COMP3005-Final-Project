"""ORM entity classes for the Health and Fitness Club Management System.

Importing this package registers every mapped class and the trigger/view
DDL hooks, so ``Base.metadata.create_all(engine)`` builds the whole schema.
"""
from .base import Base, ViewBase
from .admin import Admin
from .enrollment import Enrollment
from .group_class import CLASS_STATUSES, GroupClass
from .health_metric import HealthMetric
from .member import GENDERS, Member
from .pt_session import SESSION_STATUSES, PTSession
from .room import ROOM_TYPES, Room
from .trainer import Trainer
from .trainer_availability import AVAILABILITY_KINDS, DAY_NAMES, TrainerAvailability
from .trainer_schedule_view import TrainerScheduleEntry
from . import database_objects  # registers the triggers and the view with create_all()

__all__ = [
    "Base", "ViewBase",
    "Admin", "Enrollment", "GroupClass", "HealthMetric", "Member", "PTSession",
    "Room", "Trainer", "TrainerAvailability", "TrainerScheduleEntry",
    "AVAILABILITY_KINDS", "CLASS_STATUSES", "DAY_NAMES", "GENDERS",
    "ROOM_TYPES", "SESSION_STATUSES",
    "database_objects",
]
