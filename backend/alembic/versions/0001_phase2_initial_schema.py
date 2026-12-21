"""phase2 initial schema — 18 tables + enums + triggers + stage_order + seed

Revision ID: 0001_phase2_initial
Revises:
Create Date: 2026-12-21

Creates the full Phase 2 database scaffold approved in
docs/PHASE_2_DATABASE_DESIGN.md Revision 4.1:

  - 18 tables via the SQLAlchemy ORM metadata.
  - PostgreSQL-only features applied with ``op.execute()`` when the
    connection is PostgreSQL:
      - ``pgcrypto`` and ``citext`` extensions.
      - UUID PK server_default of ``gen_random_uuid()``.
      - ``users.email`` regex shape CHECK.
      - ``faculty_scopes`` uniqueness with ``NULLS NOT DISTINCT``.
      - Immutability triggers on ``review_runs.stage``,
        ``faculty_feedback.(run_id, finding_id)``.
      - ``audit_log`` append-only trigger (rejects UPDATE/DELETE).
      - ``stage_order(review_stage)`` SQL function marked ``STABLE``
        per PR-2 correction 1 (it reads ``stage_matrix``).
  - ``stage_matrix`` seed rows — §5.3 verbatim.

The downgrade reverses everything so an environment can be reset
cleanly during development.
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

from app.db.base import Base
import app.db.models  # register every mapper against Base.metadata


# revision identifiers, used by Alembic.
revision: str = "0001_phase2_initial"
down_revision: str | None = None
branch_labels: str | None = None
depends_on: str | None = None


# ── Postgres-only DDL fragments ────────────────────────────────────────────

_CREATE_EXTENSIONS = (
    'CREATE EXTENSION IF NOT EXISTS "pgcrypto";',
    'CREATE EXTENSION IF NOT EXISTS "citext";',
)

_SET_UUID_SERVER_DEFAULTS = (
    # Tables whose PK is ``id uuid`` get a Postgres-side default so
    # direct SQL INSERTs (admin bootstrap, migrations, ops scripts)
    # don't have to supply a UUID.
    "ALTER TABLE users            ALTER COLUMN id SET DEFAULT gen_random_uuid();",
    "ALTER TABLE teams            ALTER COLUMN id SET DEFAULT gen_random_uuid();",
    "ALTER TABLE faculty_scopes   ALTER COLUMN id SET DEFAULT gen_random_uuid();",
    "ALTER TABLE projects         ALTER COLUMN id SET DEFAULT gen_random_uuid();",
    "ALTER TABLE submissions      ALTER COLUMN id SET DEFAULT gen_random_uuid();",
    "ALTER TABLE review_runs      ALTER COLUMN id SET DEFAULT gen_random_uuid();",
    "ALTER TABLE agent1_result    ALTER COLUMN id SET DEFAULT gen_random_uuid();",
    "ALTER TABLE agent2_av_result ALTER COLUMN id SET DEFAULT gen_random_uuid();",
    "ALTER TABLE agent2_ma_result ALTER COLUMN id SET DEFAULT gen_random_uuid();",
    "ALTER TABLE findings         ALTER COLUMN id SET DEFAULT gen_random_uuid();",
    "ALTER TABLE faculty_feedback ALTER COLUMN id SET DEFAULT gen_random_uuid();",
    "ALTER TABLE corrective_actions ALTER COLUMN id SET DEFAULT gen_random_uuid();",
    "ALTER TABLE audit_log        ALTER COLUMN id SET DEFAULT gen_random_uuid();",
    "ALTER TABLE refresh_tokens   ALTER COLUMN id SET DEFAULT gen_random_uuid();",
)

_USERS_EMAIL_SHAPE_CHECK = (
    "ALTER TABLE users "
    "ADD CONSTRAINT ck_users_email_shape CHECK (email ~* '^.+@.+$');"
)

_FACULTY_SCOPES_NULLS_NOT_DISTINCT = (
    # Drop the portable UNIQUE constraint emitted by create_all() and
    # replace it with a Postgres 15+ NULLS NOT DISTINCT variant so two
    # scope rows with the same (faculty_id, NULL, NULL) are rejected.
    "ALTER TABLE faculty_scopes "
    "DROP CONSTRAINT uq_faculty_scopes_faculty_id_department_program;",
    "ALTER TABLE faculty_scopes "
    "ADD CONSTRAINT uq_faculty_scopes_faculty_id_department_program "
    "UNIQUE NULLS NOT DISTINCT (faculty_id, department, program);",
)

# §4.8 lines 457–468: BEFORE UPDATE trigger making review_runs.stage
# immutable after insert.
_REVIEW_RUNS_STAGE_IMMUTABLE_FN = r"""
CREATE OR REPLACE FUNCTION trg_review_runs_stage_immutable()
RETURNS trigger AS $$
BEGIN
  IF NEW.stage IS DISTINCT FROM OLD.stage THEN
    RAISE EXCEPTION 'review_runs.stage is immutable after insert';
  END IF;
  RETURN NEW;
END
$$ LANGUAGE plpgsql;
"""

_REVIEW_RUNS_STAGE_IMMUTABLE_TRG = """
CREATE TRIGGER chk_review_runs_stage_immutable
  BEFORE UPDATE ON review_runs
  FOR EACH ROW
  EXECUTE FUNCTION trg_review_runs_stage_immutable();
"""

# §4.16 lines 757–769: faculty_feedback (run_id, finding_id) immutable.
_FACULTY_FEEDBACK_IMMUTABLE_FN = r"""
CREATE OR REPLACE FUNCTION trg_feedback_target_immutable()
RETURNS trigger AS $$
BEGIN
  IF NEW.finding_id IS DISTINCT FROM OLD.finding_id
     OR NEW.run_id  IS DISTINCT FROM OLD.run_id THEN
    RAISE EXCEPTION 'faculty_feedback target columns are immutable';
  END IF;
  RETURN NEW;
END
$$ LANGUAGE plpgsql;
"""

_FACULTY_FEEDBACK_IMMUTABLE_TRG = """
CREATE TRIGGER chk_feedback_target_immutable
  BEFORE UPDATE ON faculty_feedback
  FOR EACH ROW
  EXECUTE FUNCTION trg_feedback_target_immutable();
"""

# §3.1 row 16 + §4.19: audit_log is append-only. Reject UPDATE and
# DELETE at the DB layer so no app bug can edit history silently.
_AUDIT_LOG_APPEND_ONLY_FN = r"""
CREATE OR REPLACE FUNCTION trg_audit_log_append_only()
RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'audit_log is append-only';
END
$$ LANGUAGE plpgsql;
"""

# One statement per entry: asyncpg prepares each execute() and rejects
# multi-command strings.
_AUDIT_LOG_APPEND_ONLY_TRG = (
    """
CREATE TRIGGER chk_audit_log_no_update
  BEFORE UPDATE ON audit_log
  FOR EACH ROW
  EXECUTE FUNCTION trg_audit_log_append_only();
""",
    """
CREATE TRIGGER chk_audit_log_no_delete
  BEFORE DELETE ON audit_log
  FOR EACH ROW
  EXECUTE FUNCTION trg_audit_log_append_only();
""",
)

# §9.1 line 1472 + PR-2 correction 1: ``stage_order`` must be STABLE
# (not IMMUTABLE) because it reads ``stage_matrix``.
_STAGE_ORDER_FN = r"""
CREATE OR REPLACE FUNCTION stage_order(s review_stage)
RETURNS integer AS $$
  SELECT order_index FROM stage_matrix WHERE stage = s
$$ LANGUAGE sql STABLE;
"""

# §5.3 matrix.
_STAGE_MATRIX_SEED = (
    "INSERT INTO stage_matrix "
    "(stage, order_index, agent1_applicable, "
    " agent2_av_applicable, agent2_ma_applicable) "
    "VALUES "
    "('R0',    0, true,  false, false), "
    "('R1',    1, true,  true,  true), "
    "('R2',    2, true,  true,  true), "
    "('FINAL', 3, true,  true,  true);"
)


_DROP_TRIGGERS = (
    "DROP TRIGGER IF EXISTS chk_audit_log_no_delete ON audit_log;",
    "DROP TRIGGER IF EXISTS chk_audit_log_no_update ON audit_log;",
    "DROP TRIGGER IF EXISTS chk_feedback_target_immutable ON faculty_feedback;",
    "DROP TRIGGER IF EXISTS chk_review_runs_stage_immutable ON review_runs;",
)

_DROP_FUNCTIONS = (
    "DROP FUNCTION IF EXISTS stage_order(review_stage);",
    "DROP FUNCTION IF EXISTS trg_audit_log_append_only();",
    "DROP FUNCTION IF EXISTS trg_feedback_target_immutable();",
    "DROP FUNCTION IF EXISTS trg_review_runs_stage_immutable();",
)


def _is_postgres() -> bool:
    bind = op.get_bind()
    return bind.dialect.name == "postgresql"


def upgrade() -> None:
    bind = op.get_bind()

    # On PostgreSQL, bring the extensions in before any table whose
    # column type (``citext``) depends on them.
    if _is_postgres():
        for stmt in _CREATE_EXTENSIONS:
            op.execute(sa.text(stmt))

    # Create all 18 tables + their enums (SQLAlchemy emits CREATE TYPE
    # for every named Enum on PostgreSQL automatically) + indexes +
    # constraints. On SQLite the dialect-aware types in
    # ``app.db.models.types`` fall back cleanly.
    Base.metadata.create_all(bind=bind)

    # PostgreSQL-only post-create DDL.
    if _is_postgres():
        for stmt in _SET_UUID_SERVER_DEFAULTS:
            op.execute(sa.text(stmt))
        op.execute(sa.text(_USERS_EMAIL_SHAPE_CHECK))
        for stmt in _FACULTY_SCOPES_NULLS_NOT_DISTINCT:
            op.execute(sa.text(stmt))
        op.execute(sa.text(_REVIEW_RUNS_STAGE_IMMUTABLE_FN))
        op.execute(sa.text(_REVIEW_RUNS_STAGE_IMMUTABLE_TRG))
        op.execute(sa.text(_FACULTY_FEEDBACK_IMMUTABLE_FN))
        op.execute(sa.text(_FACULTY_FEEDBACK_IMMUTABLE_TRG))
        op.execute(sa.text(_AUDIT_LOG_APPEND_ONLY_FN))
        for stmt in _AUDIT_LOG_APPEND_ONLY_TRG:
            op.execute(sa.text(stmt))
        op.execute(sa.text(_STAGE_ORDER_FN))

    # Seed ``stage_matrix`` on every dialect.
    op.execute(sa.text(_STAGE_MATRIX_SEED))


def downgrade() -> None:
    bind = op.get_bind()

    if _is_postgres():
        for stmt in _DROP_TRIGGERS:
            op.execute(sa.text(stmt))
        for stmt in _DROP_FUNCTIONS:
            op.execute(sa.text(stmt))

    Base.metadata.drop_all(bind=bind)

    if _is_postgres():
        # Drop the enums create_all() emitted. Ignore missing (a
        # partial downgrade on a half-migrated DB should still succeed).
        for enum_name in (
            "user_role", "review_stage", "lifecycle_status",
            "agent_run_status", "ingestion_status", "finding_source",
            "finding_severity", "project_status",
            "corrective_action_status", "revocation_reason",
        ):
            op.execute(sa.text(f"DROP TYPE IF EXISTS {enum_name};"))
