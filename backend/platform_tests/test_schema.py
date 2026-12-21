"""PostgreSQL-only schema behaviour: triggers, functions, constraints, defaults."""
from __future__ import annotations

import asyncio
import uuid

import asyncpg
import pytest
from sqlalchemy.engine import make_url

TABLES = 18
ENUMS = 10


@pytest.fixture
def sql(database_url):
    """Run statements in one transaction that is always rolled back."""
    url = make_url(database_url)

    def execute(*statements):
        async def go():
            conn = await asyncpg.connect(host=url.host, port=url.port, user=url.username,
                                         password=url.password, database=url.database)
            transaction = conn.transaction()
            await transaction.start()
            try:
                for statement in statements:
                    rows = await conn.fetch(statement)
                return [tuple(r) for r in rows]
            finally:
                await transaction.rollback()
                await conn.close()
        return asyncio.run(go())
    return execute


U, T, P, SUB, RUN, FND, FB = (str(uuid.UUID(int=i)) for i in range(1, 8))
BASE = (
    f"INSERT INTO users (id, email, role, display_name, is_active) VALUES ('{U}', 'a@b.c', 'student', 'A', true)",
    f"INSERT INTO teams (id, name, created_by, is_active) VALUES ('{T}', 'T', '{U}', true)",
    f"INSERT INTO projects (id, team_id, title, status, current_stage) VALUES ('{P}', '{T}', 'P', 'draft', 'R0')",
    f"""INSERT INTO submissions (id, project_id, stage, attempt_no, submitted_by, storage_object_key, file_sha256,
        file_size_bytes, original_filename, mime_type, ingestion_status)
        VALUES ('{SUB}', '{P}', 'R0', 1, '{U}', 'k', repeat('0', 64), 1, 'f.pdf', 'application/pdf', 'succeeded')""",
    f"""INSERT INTO review_runs (id, submission_id, stage, lifecycle_status, orchestrator_version, request_id,
        payload_schema_version) VALUES ('{RUN}', '{SUB}', 'R0', 'queued', 'v', 'r', 'v')""",
    f"""INSERT INTO findings (id, run_id, source, severity, summary, detail_json, ref_fingerprint, is_dismissed)
        VALUES ('{FND}', '{RUN}', 'agent1', 'low', 's', '{{}}', 'fp', false)""",
    f"INSERT INTO faculty_feedback (id, run_id, author_id, body) VALUES ('{FB}', '{RUN}', '{U}', 'b')",
)


def test_migration_created_everything(sql):
    assert sql("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public' "
               "AND table_type = 'BASE TABLE' AND table_name <> 'alembic_version'") == [(TABLES,)]
    assert sql("SELECT count(*) FROM pg_type WHERE typtype = 'e'") == [(ENUMS,)]
    triggers = {name for (name,) in sql("SELECT tgname FROM pg_trigger WHERE NOT tgisinternal")}
    assert triggers == {"chk_review_runs_stage_immutable", "chk_feedback_target_immutable",
                        "chk_audit_log_no_update", "chk_audit_log_no_delete"}
    assert sql("SELECT s::text FROM unnest(enum_range(NULL::review_stage)) s ORDER BY stage_order(s) DESC") == [
        ("FINAL",), ("R2",), ("R1",), ("R0",)]
    assert sql("SELECT stage::text, agent1_applicable, agent2_av_applicable, agent2_ma_applicable "
               "FROM stage_matrix ORDER BY order_index") == [
        ("R0", True, False, False), ("R1", True, True, True), ("R2", True, True, True), ("FINAL", True, True, True)]


def test_ids_are_generated_by_the_database(sql):
    [(value,)] = sql("INSERT INTO audit_log (action) VALUES ('x') RETURNING id")
    assert value


AGENT = (f"INSERT INTO {{}} (run_id, stage, status, applicable, payload_schema_version{{}}) "
         f"VALUES ('{RUN}', {{}})")

REJECTED = {
    "stage is immutable": (f"UPDATE review_runs SET stage = 'R1' WHERE id = '{RUN}'", "stage is immutable"),
    "feedback target is immutable": (
        f"UPDATE faculty_feedback SET run_id = NULL, finding_id = '{FND}'", "target columns are immutable"),
    "feedback has exactly one target": (
        f"INSERT INTO faculty_feedback (author_id, body) VALUES ('{U}', 'b')", "target_xor"),
    "e-mail shape": ("UPDATE users SET email = 'nonsense'", "ck_users_email_shape"),
    "e-mail is case-insensitive": (
        "INSERT INTO users (email, role, display_name, is_active) VALUES ('A@B.C', 'student', 'B', true)", "duplicate key"),
    "completed needs a start time": (
        "UPDATE review_runs SET lifecycle_status = 'completed', aggregate_status = 'partial', completed_at = now()",
        "lifecycle_aggregate_consistency"),
    "queued cannot carry an aggregate": (
        "UPDATE review_runs SET aggregate_status = 'needs_manual_verification'", "lifecycle_aggregate_consistency"),
    "failed needs an error": (
        "UPDATE review_runs SET lifecycle_status = 'failed', aggregate_status = 'failed', completed_at = now()",
        "lifecycle_aggregate_consistency"),
    "completed agent needs a payload": (
        AGENT.format("agent1_result", "", "'R0', 'completed', true, 'none'"), "status_payload_consistency"),
    "failed agent needs a reason": (
        AGENT.format("agent1_result", "", "'R0', 'failed', true, 'none'"), "status_reason_consistency"),
    "architecture check does not apply at R0": (
        AGENT.format("agent2_av_result", ", diagrams_detected, reason", "'R0', 'failed', true, 'none', 0, 'x'"),
        "applicable_rule"),
    "agent stage must match its run": (
        AGENT.format("agent1_result", ", reason", "'R1', 'failed', true, 'none', 'x'"), "foreign key"),
    "run-level feedback cannot back an action": (
        f"INSERT INTO corrective_actions (finding_id, feedback_id, assigned_to, status) "
        f"VALUES ('{FND}', '{FB}', '{U}', 'open')", "foreign key"),
    "one project per team": (
        f"INSERT INTO projects (team_id, title, status, current_stage) VALUES ('{T}', 'Q', 'draft', 'R0')", "duplicate key"),
    "parents cannot be deleted": (f"DELETE FROM submissions WHERE id = '{SUB}'", "foreign key"),
    "one bootstrap row": ("INSERT INTO system_bootstrap_state (id) VALUES (2)", "single_row"),
}


@pytest.mark.parametrize("statement, message", REJECTED.values(), ids=REJECTED.keys())
def test_invalid_rows_are_rejected(sql, statement, message):
    with pytest.raises(asyncpg.PostgresError, match=message):
        sql(*BASE, statement)


@pytest.mark.xfail(strict=True, reason="Known gap in the frozen design (4.8): the CHECK evaluates to NULL, "
                                       "which PostgreSQL accepts, when aggregate_status is NULL")
def test_completed_needs_an_aggregate(sql):
    with pytest.raises(asyncpg.PostgresError, match="lifecycle_aggregate_consistency"):
        sql(*BASE, "UPDATE review_runs SET lifecycle_status = 'completed', started_at = now(), completed_at = now()")


@pytest.mark.parametrize("statement", ["UPDATE audit_log SET action = 'y'", "DELETE FROM audit_log"])
def test_audit_log_is_append_only(sql, statement):
    with pytest.raises(asyncpg.PostgresError, match="append-only"):
        sql("INSERT INTO audit_log (action) VALUES ('x')", statement)


def test_scope_uniqueness_treats_nulls_as_equal(sql):
    insert = f"INSERT INTO faculty_scopes (faculty_id, department) VALUES ('{U}', 'CSE')"
    with pytest.raises(asyncpg.UniqueViolationError):
        sql(BASE[0], insert, insert)


def test_one_action_in_progress_per_finding(sql):
    insert = f"INSERT INTO corrective_actions (finding_id, assigned_to, status) VALUES ('{FND}', '{U}', '{{}}')"
    sql(*BASE, insert.format("open"), insert.format("open"), insert.format("in_progress"))
    with pytest.raises(asyncpg.UniqueViolationError):
        sql(*BASE, insert.format("in_progress"), insert.format("in_progress"))
