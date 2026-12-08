"""Admin: administrative staff who manage rooms and the class schedule."""
from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Identity, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base

if TYPE_CHECKING:
    from .group_class import GroupClass


class Admin(Base):
    # "admin_staff" avoids confusion with PostgreSQL role names.
    __tablename__ = "admin_staff"

    admin_id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    first_name: Mapped[str] = mapped_column(String(50))
    last_name: Mapped[str] = mapped_column(String(50))
    email: Mapped[str] = mapped_column(String(255), unique=True)

    # MANAGES (1:N): an admin creates and manages many group classes.
    classes_created: Mapped[list[GroupClass]] = relationship(back_populates="created_by")

    __table_args__ = (
        CheckConstraint("email = lower(email) AND position('@' in email) > 1", name="email_format"),
    )

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"

    def __repr__(self) -> str:
        return f"<Admin {self.admin_id} {self.email}>"
