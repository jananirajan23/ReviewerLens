"""
Phase 2 PR-2 — findings / faculty_feedback / corrective_actions.

Tables: findings (§4.14), faculty_feedback (§4.16), corrective_actions
(§4.18). Cross-finding integrity is a declarative composite FK
(§5.6); the only trigger here is §4.16's immutability on
``faculty_feedback.(run_id, finding_id)``.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    UniqueConstraint,
    func,
    text as sql_text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Boolean, Text, Uuid

from app.db.base import Base
from app.db.models.enums import (
    CORRECTIVE_ACTION_STATUS,
    FINDING_SEVERITY,
    FINDING_SOURCE,
)
from app.db.models.types import jsonb_type


# ── findings (§4.14) ───────────────────────────────────────────────────────


class Finding(Base):
    __tablename__ = "findings"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), primary_key=True, default=uuid.uuid4,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey("review_runs.id", ondelete="RESTRICT", onupdate="RESTRICT"),
        nullable=False,
    )
    source: Mapped[str] = mapped_column(FINDING_SOURCE, nullable=False)
    severity: Mapped[str] = mapped_column(FINDING_SEVERITY, nullable=False)
    summary: Mapped[str] = mapped_column(Text(), nullable=False)
    detail_json: Mapped[dict] = mapped_column(jsonb_type(), nullable=False)
    ref_fingerprint: Mapped[str] = mapped_column(Text(), nullable=False)
    is_dismissed: Mapped[bool] = mapped_column(
        Boolean(), nullable=False, default=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    __table_args__ = (
        CheckConstraint("length(summary) <= 512", name="summary_length"),
        CheckConstraint(
            "length(ref_fingerprint) <= 128", name="ref_fingerprint_length",
        ),
        # Dedup scope — assumption A9.
        UniqueConstraint(
            "run_id", "source", "ref_fingerprint",
            name="uq_findings_run_id_source_ref_fingerprint",
        ),
        Index("ix_findings_run_id", "run_id"),
        Index("ix_findings_ref_fingerprint", "ref_fingerprint"),
        Index(
            "ix_findings_run_id_is_dismissed", "run_id", "is_dismissed",
        ),
    )


# ── faculty_feedback (§4.16) ───────────────────────────────────────────────


class FacultyFeedback(Base):
    __tablename__ = "faculty_feedback"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), primary_key=True, default=uuid.uuid4,
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(),
        ForeignKey("review_runs.id", ondelete="RESTRICT", onupdate="RESTRICT"),
        nullable=True,
    )
    finding_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(),
        ForeignKey("findings.id", ondelete="RESTRICT", onupdate="RESTRICT"),
        nullable=True,
    )
    author_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey("users.id", ondelete="RESTRICT", onupdate="RESTRICT"),
        nullable=False,
    )
    body: Mapped[str] = mapped_column(Text(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    __table_args__ = (
        # XOR — §4.16 verbatim. The portable form uses CASE instead of
        # Postgres's ``::int`` cast so ``create_all()`` works on SQLite
        # too; both forms evaluate to the same truth table.
        CheckConstraint(
            "(CASE WHEN run_id IS NOT NULL THEN 1 ELSE 0 END) + "
            "(CASE WHEN finding_id IS NOT NULL THEN 1 ELSE 0 END) = 1",
            name="target_xor",
        ),
        CheckConstraint("length(body) <= 4096", name="body_length"),
        # Target of corrective_actions.(feedback_id, finding_id) composite FK.
        UniqueConstraint("id", "finding_id", name="uq_faculty_feedback_id_finding_id"),
        Index("ix_faculty_feedback_run_id", "run_id"),
        Index("ix_faculty_feedback_finding_id", "finding_id"),
        Index("ix_faculty_feedback_author_id", "author_id"),
    )


# ── corrective_actions (§4.18) ─────────────────────────────────────────────


class CorrectiveAction(Base):
    __tablename__ = "corrective_actions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), primary_key=True, default=uuid.uuid4,
    )
    finding_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey("findings.id", ondelete="RESTRICT", onupdate="RESTRICT"),
        nullable=False,
    )
    feedback_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    assigned_to: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey("users.id", ondelete="RESTRICT", onupdate="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        CORRECTIVE_ACTION_STATUS, nullable=False, default="open",
    )
    resolution_submission_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(),
        ForeignKey(
            "submissions.id", ondelete="RESTRICT", onupdate="RESTRICT",
        ),
        nullable=True,
    )
    due_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    closed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    __table_args__ = (
        # Composite FK — §4.18 verbatim; cross-finding integrity.
        # When feedback_id IS NULL the FK is MATCH SIMPLE and skips.
        ForeignKeyConstraint(
            ["feedback_id", "finding_id"],
            ["faculty_feedback.id", "faculty_feedback.finding_id"],
            name="fk_corrective_actions_feedback_id_finding_id_faculty_feedback",
            ondelete="RESTRICT",
            onupdate="RESTRICT",
        ),
        # Partial unique index — §4.18 line 890: "UNIQUE (finding_id)
        # WHERE status = 'in_progress'". Expressed via Index with
        # ``postgresql_where``; on SQLite it falls back to no partial.
        Index(
            "uq_corrective_actions_finding_id_in_progress",
            "finding_id",
            unique=True,
            postgresql_where=sql_text("status = 'in_progress'"),
            sqlite_where=sql_text("status = 'in_progress'"),
        ),
        Index("ix_corrective_actions_finding_id", "finding_id"),
        Index("ix_corrective_actions_assigned_to", "assigned_to"),
        Index("ix_corrective_actions_status", "status"),
    )
