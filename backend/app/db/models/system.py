"""
Phase 2 PR-2 — audit, refresh tokens, bootstrap.

Tables: audit_log (§4.19 + A11), refresh_tokens (§4.17),
system_bootstrap_state (§4.20).
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    UniqueConstraint,
    func,
    text as sql_text,
)
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Text, Uuid

from app.db.base import Base
from app.db.models.enums import REVOCATION_REASON
from app.db.models.types import bytea_type, citext_type, inet_type, jsonb_type


# ── audit_log (§4.19 + A11) ────────────────────────────────────────────────


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), primary_key=True, default=uuid.uuid4,
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(),
        ForeignKey("users.id", ondelete="RESTRICT", onupdate="RESTRICT"),
        nullable=True,
    )
    action: Mapped[str] = mapped_column(Text(), nullable=False)
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(),
        ForeignKey("projects.id", ondelete="RESTRICT", onupdate="RESTRICT"),
        nullable=True,
    )
    submission_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(),
        ForeignKey("submissions.id", ondelete="RESTRICT", onupdate="RESTRICT"),
        nullable=True,
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(),
        ForeignKey("review_runs.id", ondelete="RESTRICT", onupdate="RESTRICT"),
        nullable=True,
    )
    target_type: Mapped[str | None] = mapped_column(Text(), nullable=True)
    target_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(), nullable=True)
    details_json: Mapped[dict | None] = mapped_column(jsonb_type(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    __table_args__ = (
        CheckConstraint("length(action) <= 128", name="action_length"),
        CheckConstraint(
            "target_type IS NULL OR length(target_type) <= 64",
            name="target_type_length",
        ),
        Index("ix_audit_log_created_at", "created_at"),
        Index("ix_audit_log_action_created_at", "action", "created_at"),
        Index("ix_audit_log_actor_id_created_at", "actor_id", "created_at"),
        Index("ix_audit_log_run_id", "run_id"),
        Index("ix_audit_log_project_id", "project_id"),
        Index("ix_audit_log_submission_id", "submission_id"),
    )


# ── refresh_tokens (§4.17) ─────────────────────────────────────────────────


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), primary_key=True, default=uuid.uuid4,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(),
        ForeignKey("users.id", ondelete="RESTRICT", onupdate="RESTRICT"),
        nullable=False,
    )
    family_id: Mapped[uuid.UUID] = mapped_column(Uuid(), nullable=False)
    token_hash: Mapped[bytes] = mapped_column(
        bytea_type(), nullable=False, unique=True,
    )
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    replaced_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(),
        ForeignKey(
            "refresh_tokens.id", ondelete="RESTRICT", onupdate="RESTRICT",
        ),
        nullable=True,
    )
    user_agent: Mapped[str | None] = mapped_column(Text(), nullable=True)
    ip: Mapped[str | None] = mapped_column(inet_type(), nullable=True)
    revocation_reason: Mapped[str | None] = mapped_column(
        REVOCATION_REASON, nullable=True,
    )

    __table_args__ = (
        CheckConstraint(
            "revoked_at IS NULL OR revocation_reason IS NOT NULL",
            name="revoked_requires_reason",
        ),
        CheckConstraint(
            "revocation_reason IS NULL OR revoked_at IS NOT NULL",
            name="reason_requires_revoked_at",
        ),
        Index("ix_refresh_tokens_family_id_revoked_at", "family_id", "revoked_at"),
        Index("ix_refresh_tokens_user_id_expires_at", "user_id", "expires_at"),
        Index(
            "ix_refresh_tokens_revoked_at",
            "revoked_at",
            postgresql_where=sql_text("revoked_at IS NOT NULL"),
            sqlite_where=sql_text("revoked_at IS NOT NULL"),
        ),
    )


# ── system_bootstrap_state (§4.20) ─────────────────────────────────────────


class SystemBootstrapState(Base):
    __tablename__ = "system_bootstrap_state"

    id: Mapped[int] = mapped_column(
        SmallInteger(), primary_key=True, autoincrement=False,
    )
    bootstrap_token_hash: Mapped[bytes | None] = mapped_column(
        bytea_type(), nullable=True,
    )
    claimed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True,
    )
    claimed_by_email: Mapped[str | None] = mapped_column(citext_type(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    __table_args__ = (
        CheckConstraint("id = 1", name="single_row"),
    )
