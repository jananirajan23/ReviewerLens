"""
Phase 2 PR-2 — review workflow models.

Tables: submissions (§4.7), review_runs (§4.8), run_claims (§4.8a),
agent1_result (§4.10), agent2_av_result (§4.11), agent2_ma_result
(§4.12).
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    UniqueConstraint,
    func,
    text as sql_text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import CHAR, Text, Uuid

from app.db.base import Base
from app.db.models.enums import (
    AGENT_RUN_STATUS,
    INGESTION_STATUS,
    LIFECYCLE_STATUS,
    REVIEW_STAGE,
)
from app.db.models.types import jsonb_type, text_array_type


# ── submissions (§4.7) ─────────────────────────────────────────────────────


class Submission(Base):
    __tablename__ = "submissions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), primary_key=True, default=uuid.uuid4,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey("projects.id", ondelete="RESTRICT", onupdate="RESTRICT"),
        nullable=False,
    )
    stage: Mapped[str] = mapped_column(REVIEW_STAGE, nullable=False)
    attempt_no: Mapped[int] = mapped_column(Integer(), nullable=False)
    submitted_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey("users.id", ondelete="RESTRICT", onupdate="RESTRICT"),
        nullable=False,
    )
    storage_object_key: Mapped[str] = mapped_column(
        Text(), nullable=False, unique=True,
    )
    staging_object_key: Mapped[str | None] = mapped_column(Text(), nullable=True)
    file_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger(), nullable=False)
    original_filename: Mapped[str] = mapped_column(Text(), nullable=False)
    mime_type: Mapped[str] = mapped_column(
        Text(), nullable=False, default="application/pdf",
    )
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    ingestion_status: Mapped[str] = mapped_column(
        INGESTION_STATUS, nullable=False, default="pending",
    )
    ingestion_errors: Mapped[dict | None] = mapped_column(jsonb_type(), nullable=True)
    overrides_json: Mapped[dict | None] = mapped_column(jsonb_type(), nullable=True)

    __table_args__ = (
        CheckConstraint("attempt_no >= 1", name="attempt_no_positive"),
        CheckConstraint("file_size_bytes > 0", name="file_size_positive"),
        UniqueConstraint(
            "project_id", "stage", "attempt_no",
            name="uq_submissions_project_id_stage_attempt_no",
        ),
        UniqueConstraint(
            "project_id", "stage", "file_sha256",
            name="uq_submissions_project_id_stage_file_sha256",
        ),
        Index("ix_submissions_project_id", "project_id"),
        Index("ix_submissions_ingestion_status", "ingestion_status"),
    )


# ── review_runs (§4.8) ─────────────────────────────────────────────────────


class ReviewRun(Base):
    __tablename__ = "review_runs"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), primary_key=True, default=uuid.uuid4,
    )
    submission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey("submissions.id", ondelete="RESTRICT", onupdate="RESTRICT"),
        nullable=False,
        unique=True,
    )
    stage: Mapped[str] = mapped_column(REVIEW_STAGE, nullable=False)
    lifecycle_status: Mapped[str] = mapped_column(LIFECYCLE_STATUS, nullable=False)
    aggregate_status: Mapped[str | None] = mapped_column(
        AGENT_RUN_STATUS, nullable=True,
    )
    processing_warnings: Mapped[list[str] | None] = mapped_column(
        text_array_type(), nullable=True,
    )
    queued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    duration_ms: Mapped[int | None] = mapped_column(Integer(), nullable=True)
    orchestrator_version: Mapped[str] = mapped_column(Text(), nullable=False)
    request_id: Mapped[str] = mapped_column(Text(), nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text(), nullable=True)
    payload_schema_version: Mapped[str] = mapped_column(Text(), nullable=False)

    __table_args__ = (
        # UNIQUE (id, stage) is the target of the composite FKs on
        # the three agent-result tables — §4.8 lines 442–444.
        UniqueConstraint("id", "stage", name="uq_review_runs_id_stage"),
        # Six-value aggregate: §4.8 CHECK verbatim.
        CheckConstraint(
            """
            (lifecycle_status IN ('queued','running')
               AND aggregate_status IS NULL
               AND completed_at IS NULL)
            OR
            (lifecycle_status = 'completed'
               AND aggregate_status IN (
                   'completed','partial','needs_manual_verification',
                   'skipped_missing_inputs','failed','not_applicable')
               AND started_at IS NOT NULL
               AND completed_at IS NOT NULL
               AND last_error IS NULL)
            OR
            (lifecycle_status = 'failed'
               AND aggregate_status = 'failed'
               AND completed_at IS NOT NULL
               AND last_error IS NOT NULL)
            """,
            name="lifecycle_aggregate_consistency",
        ),
        CheckConstraint(
            "started_at IS NULL OR started_at >= queued_at",
            name="started_after_queued",
        ),
        CheckConstraint(
            "completed_at IS NULL "
            "OR completed_at >= COALESCE(started_at, queued_at)",
            name="completed_after_started",
        ),
        Index("ix_review_runs_lifecycle_status", "lifecycle_status"),
        Index("ix_review_runs_queued_at", "queued_at"),
    )


# ── run_claims (§4.8a) ─────────────────────────────────────────────────────


class RunClaim(Base):
    __tablename__ = "run_claims"

    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey("review_runs.id", ondelete="RESTRICT", onupdate="RESTRICT"),
        primary_key=True,
    )
    worker_id: Mapped[str] = mapped_column(Text(), nullable=False)
    claimed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    heartbeat_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
    )

    __table_args__ = (
        Index("ix_run_claims_expires_at", "expires_at"),
    )


# ── Shared agent-result factory ─────────────────────────────────────────────


def _agent_result_table_args(
    *,
    table_name: str,
    agent_applicable_rule: str,
    composite_fk_name: str,
) -> tuple:
    """Return the common ``__table_args__`` for an agent-result table.

    All three agent-result tables share: composite FK to
    ``review_runs(id, stage)``, four CHECKs (status↔payload,
    status↔reason, applicability, schema-version), and a UNIQUE on
    ``run_id``.
    """
    return (
        UniqueConstraint("run_id", name=f"uq_{table_name}_run_id"),
        ForeignKeyConstraint(
            ["run_id", "stage"],
            ["review_runs.id", "review_runs.stage"],
            name=composite_fk_name,
            ondelete="RESTRICT",
            onupdate="RESTRICT",
        ),
        CheckConstraint(
            """
            (status IN ('completed','partial','needs_manual_verification')
               AND payload_json IS NOT NULL)
            OR
            (status IN ('failed','skipped_missing_inputs','not_applicable')
               AND payload_json IS NULL)
            """,
            name="status_payload_consistency",
        ),
        CheckConstraint(
            """
            (status IN ('failed','skipped_missing_inputs')
               AND reason IS NOT NULL AND length(reason) > 0)
            OR
            (status NOT IN ('failed','skipped_missing_inputs'))
            """,
            name="status_reason_consistency",
        ),
        CheckConstraint(agent_applicable_rule, name="applicable_rule"),
        CheckConstraint(
            """
            (payload_json IS NULL AND payload_schema_version = 'none')
            OR
            (payload_json IS NOT NULL AND payload_schema_version <> 'none')
            """,
            name="schema_version_consistency",
        ),
    )


# ── agent1_result (§4.10) ──────────────────────────────────────────────────


class Agent1Result(Base):
    __tablename__ = "agent1_result"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), primary_key=True, default=uuid.uuid4,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid(), nullable=False)
    stage: Mapped[str] = mapped_column(REVIEW_STAGE, nullable=False)
    status: Mapped[str] = mapped_column(AGENT_RUN_STATUS, nullable=False)
    applicable: Mapped[bool] = mapped_column(nullable=False)
    reason: Mapped[str | None] = mapped_column(Text(), nullable=True)
    warnings: Mapped[list[str] | None] = mapped_column(
        text_array_type(), nullable=True,
    )
    payload_json: Mapped[dict | None] = mapped_column(jsonb_type(), nullable=True)
    payload_schema_version: Mapped[str] = mapped_column(Text(), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )

    __table_args__ = _agent_result_table_args(
        table_name="agent1_result",
        # §4.10: agent1 is applicable at every stage.
        agent_applicable_rule="applicable = true AND status <> 'not_applicable'",
        composite_fk_name="fk_agent1_result_run_id_stage_review_runs",
    )


# ── agent2_av_result (§4.11) ───────────────────────────────────────────────


class Agent2AvResult(Base):
    __tablename__ = "agent2_av_result"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), primary_key=True, default=uuid.uuid4,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid(), nullable=False)
    stage: Mapped[str] = mapped_column(REVIEW_STAGE, nullable=False)
    status: Mapped[str] = mapped_column(AGENT_RUN_STATUS, nullable=False)
    applicable: Mapped[bool] = mapped_column(nullable=False)
    reason: Mapped[str | None] = mapped_column(Text(), nullable=True)
    warnings: Mapped[list[str] | None] = mapped_column(
        text_array_type(), nullable=True,
    )
    av_payload_json: Mapped[dict | None] = mapped_column(jsonb_type(), nullable=True)
    payload_schema_version: Mapped[str] = mapped_column(Text(), nullable=False)
    diagrams_detected: Mapped[int] = mapped_column(
        Integer(), nullable=False, default=0,
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )

    __table_args__ = (
        UniqueConstraint("run_id", name="uq_agent2_av_result_run_id"),
        ForeignKeyConstraint(
            ["run_id", "stage"],
            ["review_runs.id", "review_runs.stage"],
            name="fk_agent2_av_result_run_id_stage_review_runs",
            ondelete="RESTRICT",
            onupdate="RESTRICT",
        ),
        CheckConstraint(
            """
            (status IN ('completed','partial','needs_manual_verification')
               AND av_payload_json IS NOT NULL)
            OR
            (status IN ('failed','skipped_missing_inputs','not_applicable')
               AND av_payload_json IS NULL)
            """,
            name="status_payload_consistency",
        ),
        CheckConstraint(
            """
            (status IN ('failed','skipped_missing_inputs')
               AND reason IS NOT NULL AND length(reason) > 0)
            OR
            (status NOT IN ('failed','skipped_missing_inputs'))
            """,
            name="status_reason_consistency",
        ),
        CheckConstraint(
            """
            (stage = 'R0' AND applicable = false AND status = 'not_applicable')
            OR
            (stage IN ('R1','R2','FINAL')
               AND applicable = true
               AND status <> 'not_applicable')
            """,
            name="applicable_rule",
        ),
        CheckConstraint(
            """
            (av_payload_json IS NULL AND payload_schema_version = 'none')
            OR
            (av_payload_json IS NOT NULL AND payload_schema_version <> 'none')
            """,
            name="schema_version_consistency",
        ),
        CheckConstraint(
            "diagrams_detected >= 0", name="diagrams_detected_nonneg",
        ),
    )


# ── agent2_ma_result (§4.12) — same shape as §4.11 ────────────────────────


class Agent2MaResult(Base):
    __tablename__ = "agent2_ma_result"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), primary_key=True, default=uuid.uuid4,
    )
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid(), nullable=False)
    stage: Mapped[str] = mapped_column(REVIEW_STAGE, nullable=False)
    status: Mapped[str] = mapped_column(AGENT_RUN_STATUS, nullable=False)
    applicable: Mapped[bool] = mapped_column(nullable=False)
    reason: Mapped[str | None] = mapped_column(Text(), nullable=True)
    warnings: Mapped[list[str] | None] = mapped_column(
        text_array_type(), nullable=True,
    )
    ma_payload_json: Mapped[dict | None] = mapped_column(jsonb_type(), nullable=True)
    payload_schema_version: Mapped[str] = mapped_column(Text(), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )

    __table_args__ = (
        UniqueConstraint("run_id", name="uq_agent2_ma_result_run_id"),
        ForeignKeyConstraint(
            ["run_id", "stage"],
            ["review_runs.id", "review_runs.stage"],
            name="fk_agent2_ma_result_run_id_stage_review_runs",
            ondelete="RESTRICT",
            onupdate="RESTRICT",
        ),
        CheckConstraint(
            """
            (status IN ('completed','partial','needs_manual_verification')
               AND ma_payload_json IS NOT NULL)
            OR
            (status IN ('failed','skipped_missing_inputs','not_applicable')
               AND ma_payload_json IS NULL)
            """,
            name="status_payload_consistency",
        ),
        CheckConstraint(
            """
            (status IN ('failed','skipped_missing_inputs')
               AND reason IS NOT NULL AND length(reason) > 0)
            OR
            (status NOT IN ('failed','skipped_missing_inputs'))
            """,
            name="status_reason_consistency",
        ),
        CheckConstraint(
            """
            (stage = 'R0' AND applicable = false AND status = 'not_applicable')
            OR
            (stage IN ('R1','R2','FINAL')
               AND applicable = true
               AND status <> 'not_applicable')
            """,
            name="applicable_rule",
        ),
        CheckConstraint(
            """
            (ma_payload_json IS NULL AND payload_schema_version = 'none')
            OR
            (ma_payload_json IS NOT NULL AND payload_schema_version <> 'none')
            """,
            name="schema_version_consistency",
        ),
    )
