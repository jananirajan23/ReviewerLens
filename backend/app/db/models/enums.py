"""
Phase 2 PR-2 — PostgreSQL enum type declarations.

Each ``sa.Enum`` is declared with an explicit ``name`` so Alembic
emits a stable ``CREATE TYPE`` statement on PostgreSQL. On SQLite
(tests) ``sa.Enum`` falls back to ``VARCHAR`` + a CHECK constraint.

Values are copied from the design (docs/PHASE_2_DATABASE_DESIGN.md):

- ``user_role`` — §4.1
- ``review_stage`` — §4.7 / §4.8 / §5.3
- ``lifecycle_status`` — §4.8
- ``agent_run_status`` — §4.8 / §4.10 / §5.4 (six Phase 1 values plus
  the §4.8 CHECK's ``not_applicable`` disjunct, which is included for
  forward compatibility — §4.8 CHECK accepts it)
- ``ingestion_status`` — §4.7
- ``finding_source`` — approved assumption A7
- ``finding_severity`` — approved assumption A8
- ``project_status`` — approved assumption A6
- ``corrective_action_status`` — §4.18
- ``revocation_reason`` — §4.17 / §10.2
- ``feedback_target`` — derived from §4.16 XOR (helper for the ORM
  side of the XOR constraint; not persisted as a column)
"""
from __future__ import annotations

from sqlalchemy import Enum


# Pre-built Enum factories so every mapper reuses the exact same
# instance (Alembic requires identity to avoid duplicate CREATE TYPEs).

USER_ROLE = Enum(
    "student", "faculty", "admin",
    name="user_role",
)

REVIEW_STAGE = Enum(
    "R0", "R1", "R2", "FINAL",
    name="review_stage",
)

LIFECYCLE_STATUS = Enum(
    "queued", "running", "completed", "failed",
    name="lifecycle_status",
)

AGENT_RUN_STATUS = Enum(
    "completed", "partial", "needs_manual_verification",
    "failed", "skipped_missing_inputs", "not_applicable",
    name="agent_run_status",
)

INGESTION_STATUS = Enum(
    "pending", "succeeded", "failed",
    name="ingestion_status",
)

FINDING_SOURCE = Enum(
    "agent1", "agent2av", "agent2ma",
    name="finding_source",
)

FINDING_SEVERITY = Enum(
    "info", "low", "medium", "high", "critical",
    name="finding_severity",
)

PROJECT_STATUS = Enum(
    "draft", "in_review", "needs_revision", "approved", "archived",
    name="project_status",
)

CORRECTIVE_ACTION_STATUS = Enum(
    "open", "in_progress", "submitted", "resolved", "rejected",
    name="corrective_action_status",
)

REVOCATION_REASON = Enum(
    "rotated", "logout", "password_change", "role_change",
    "family_reuse", "admin", "expired",
    name="revocation_reason",
)
