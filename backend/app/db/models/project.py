"""
Phase 2 PR-2 — project + stage_matrix models.

Tables: projects (§4.2–4.6 + §9.1 + A5/A6), stage_matrix (§3.1 + §5.3 +
§9.1 line 1472). ``current_stage`` is FK → ``stage_matrix.stage`` per
PR-2 correction 2.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    UniqueConstraint,
    func,
    text as sql_text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Boolean, Integer, Text, Uuid

from app.db.base import Base
from app.db.models.enums import PROJECT_STATUS, REVIEW_STAGE


class StageMatrix(Base):
    """4-row seeded lookup mirroring ``backend/app/review/stages.py``.

    ``order_index`` powers §9.1's cumulative stage-unlocking rule.
    """
    __tablename__ = "stage_matrix"

    stage: Mapped[str] = mapped_column(REVIEW_STAGE, primary_key=True)
    order_index: Mapped[int] = mapped_column(Integer(), nullable=False, unique=True)
    agent1_applicable: Mapped[bool] = mapped_column(Boolean(), nullable=False)
    agent2_av_applicable: Mapped[bool] = mapped_column(Boolean(), nullable=False)
    agent2_ma_applicable: Mapped[bool] = mapped_column(Boolean(), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "order_index >= 0 AND order_index <= 3",
            name="order_index_range",
        ),
    )


class Project(Base):
    """One per team (§2). ``current_stage`` is FK → stage_matrix (PR-2 fix 2)."""
    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), primary_key=True, default=uuid.uuid4,
    )
    team_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey("teams.id", ondelete="RESTRICT", onupdate="RESTRICT"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(Text(), nullable=False)
    status: Mapped[str] = mapped_column(
        PROJECT_STATUS, nullable=False, default="draft",
    )
    current_stage: Mapped[str] = mapped_column(
        REVIEW_STAGE,
        ForeignKey(
            "stage_matrix.stage", ondelete="RESTRICT", onupdate="RESTRICT",
        ),
        nullable=False,
        default="R0",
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
        UniqueConstraint("team_id", name="uq_projects_team_id"),
        CheckConstraint("length(title) <= 256", name="title_length"),
        CheckConstraint(
            "department IS NULL OR length(department) <= 128",
            name="department_length",
        ),
        CheckConstraint(
            "program IS NULL OR length(program) <= 128",
            name="program_length",
        ),
        Index("ix_projects_status", "status"),
        Index("ix_projects_current_stage", "current_stage"),
        Index(
            "ix_projects_department_program",
            "department",
            "program",
        ),
    )
