"""
Phase 2 PR-2 — identity models.

Tables: users (§4.1), teams (§4.2–4.6 + A1/A2), team_members
(§4.2–4.6 + A3), faculty_scopes (§4.2–4.6 + A4).
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    PrimaryKeyConstraint,
    UniqueConstraint,
    func,
    text as sql_text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Boolean, Text, Uuid

from app.db.base import Base
from app.db.models.enums import USER_ROLE
from app.db.models.types import citext_type


# Model-side UUID default so create_all() works on SQLite; the Alembic
# migration also sets ``server_default=gen_random_uuid()`` on PostgreSQL
# so the database generates ids when the ORM is bypassed.


class User(Base):
    """Authenticated identity — students, faculty, admins (§4.1)."""
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), primary_key=True, default=uuid.uuid4,
    )
    email: Mapped[str] = mapped_column(citext_type(), nullable=False, unique=True)
    role: Mapped[str] = mapped_column(USER_ROLE, nullable=False)
    display_name: Mapped[str] = mapped_column(Text(), nullable=False)
    password_hash: Mapped[str | None] = mapped_column(Text(), nullable=True)
    sso_subject: Mapped[str | None] = mapped_column(Text(), nullable=True)
    password_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean(), nullable=False, default=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    # Portable CHECKs only: the Postgres-only ``email ~* '…'`` regex
    # shape is added by the initial Alembic migration on Postgres.
    __table_args__ = (
        CheckConstraint("length(display_name) <= 128", name="display_name_length"),
        Index("ix_users_role", "role"),
    )


class Team(Base):
    """Student team (§3.1 row 3) — parent of one project (§2)."""
    __tablename__ = "teams"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), primary_key=True, default=uuid.uuid4,
    )
    name: Mapped[str] = mapped_column(Text(), nullable=False, unique=True)
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey("users.id", ondelete="RESTRICT", onupdate="RESTRICT"),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean(), nullable=False, default=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    __table_args__ = (
        CheckConstraint("length(name) <= 128", name="name_length"),
        Index("ix_teams_created_by", "created_by"),
    )


class TeamMember(Base):
    """User ↔ team M:N link (§3.1 row 2). A3: one team per user."""
    __tablename__ = "team_members"

    team_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey("teams.id", ondelete="RESTRICT", onupdate="RESTRICT"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey("users.id", ondelete="RESTRICT", onupdate="RESTRICT"),
        nullable=False,
    )
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    __table_args__ = (
        PrimaryKeyConstraint("team_id", "user_id", name="pk_team_members"),
        UniqueConstraint("user_id", name="uq_team_members_user_id"),
    )


class FacultyScope(Base):
    """Faculty → department / program scope (§3.1 row 4 + A4)."""
    __tablename__ = "faculty_scopes"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), primary_key=True, default=uuid.uuid4,
    )
    faculty_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey("users.id", ondelete="RESTRICT", onupdate="RESTRICT"),
        nullable=False,
    )
    department: Mapped[str | None] = mapped_column(Text(), nullable=True)
    program: Mapped[str | None] = mapped_column(Text(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    __table_args__ = (
        CheckConstraint(
            "department IS NOT NULL OR program IS NOT NULL",
            name="scope_nonempty",
        ),
        CheckConstraint(
            "department IS NULL OR length(department) <= 128",
            name="department_length",
        ),
        CheckConstraint(
            "program IS NULL OR length(program) <= 128",
            name="program_length",
        ),
        # NULLS NOT DISTINCT only matters on Postgres; on SQLite the
        # (NULL,NULL) rows would be considered distinct anyway. The
        # migration handles the dialect-specific NULLS NOT DISTINCT.
        UniqueConstraint(
            "faculty_id", "department", "program",
            name="uq_faculty_scopes_faculty_id_department_program",
        ),
        Index("ix_faculty_scopes_department_program", "department", "program"),
    )
