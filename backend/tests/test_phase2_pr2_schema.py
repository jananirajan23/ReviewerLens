"""
Phase 2 PR-2 — schema scaffold tests.

Scope
-----
These tests verify the declarative schema itself:

- The 18 ORM models are importable and register against
  ``Base.metadata``.
- Every enum, constraint, FK, index and composite relationship named
  in docs/PHASE_2_DATABASE_DESIGN.md is present on the ORM side.
- ``alembic upgrade head`` and ``downgrade base`` both run cleanly
  against an aiosqlite in-memory database (no live PostgreSQL is
  required; the migration's Postgres-only DDL is gated by dialect).
- ``stage_matrix`` is seeded with exactly the four rows from §5.3.
- The seeded matrix matches ``backend/app/review/stages.py``.
- Phase 1 behaviour is not broken by PR-2's addition of the models
  package (``/health`` and ``/api/reviews/preview`` routes still
  registered).
"""
from __future__ import annotations

import pathlib
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from app.db.base import Base
import app.db.models  # register mappers


# ── Model / metadata structure ─────────────────────────────────────────────


EXPECTED_TABLES: set[str] = {
    "users", "teams", "team_members", "faculty_scopes",
    "projects", "stage_matrix",
    "submissions", "review_runs", "run_claims",
    "agent1_result", "agent2_av_result", "agent2_ma_result",
    "findings", "faculty_feedback", "corrective_actions",
    "audit_log", "refresh_tokens", "system_bootstrap_state",
}


def test_metadata_has_all_18_tables():
    names = set(Base.metadata.tables.keys())
    assert names == EXPECTED_TABLES, (
        f"Missing: {EXPECTED_TABLES - names};  Extra: {names - EXPECTED_TABLES}"
    )


@pytest.mark.parametrize(
    "table,column,enum_name",
    [
        ("users", "role", "user_role"),
        ("projects", "status", "project_status"),
        ("projects", "current_stage", "review_stage"),
        ("stage_matrix", "stage", "review_stage"),
        ("submissions", "stage", "review_stage"),
        ("submissions", "ingestion_status", "ingestion_status"),
        ("review_runs", "stage", "review_stage"),
        ("review_runs", "lifecycle_status", "lifecycle_status"),
        ("review_runs", "aggregate_status", "agent_run_status"),
        ("agent1_result", "status", "agent_run_status"),
        ("findings", "source", "finding_source"),
        ("findings", "severity", "finding_severity"),
        ("corrective_actions", "status", "corrective_action_status"),
        ("refresh_tokens", "revocation_reason", "revocation_reason"),
    ],
)
def test_expected_enum_columns(table, column, enum_name):
    col = Base.metadata.tables[table].columns[column]
    enum_type = getattr(col.type, "enum_class", None)
    # SA's Enum exposes ``name`` either way.
    assert col.type.name == enum_name, (
        f"{table}.{column} enum name is {col.type.name!r}, expected {enum_name!r}"
    )


def test_review_runs_composite_unique_present():
    """§4.8 UNIQUE (id, stage) is the FK target for the three agent results."""
    rr = Base.metadata.tables["review_runs"]
    found = [
        tuple(c.name for c in uc.columns)
        for uc in rr.constraints
        if type(uc).__name__ == "UniqueConstraint"
    ]
    assert ("id", "stage") in found or ("stage", "id") in found


def test_faculty_feedback_composite_unique_present():
    """§4.16 UNIQUE (id, finding_id) is the target of the §4.18 FK."""
    ff = Base.metadata.tables["faculty_feedback"]
    found = [
        tuple(c.name for c in uc.columns)
        for uc in ff.constraints
        if type(uc).__name__ == "UniqueConstraint"
    ]
    assert ("id", "finding_id") in found


def test_corrective_actions_composite_fk_present():
    """§4.18 (feedback_id, finding_id) → faculty_feedback (id, finding_id)."""
    ca = Base.metadata.tables["corrective_actions"]
    composite_fks = [
        (sorted(fk.column_keys), fk.referred_table.name)
        for fk in ca.foreign_key_constraints
        if len(fk.columns) == 2
    ]
    assert (sorted(["feedback_id", "finding_id"]), "faculty_feedback") in composite_fks


@pytest.mark.parametrize("table", ["agent1_result", "agent2_av_result", "agent2_ma_result"])
def test_agent_result_composite_fk_to_review_runs(table):
    t = Base.metadata.tables[table]
    composite_fks = [
        (sorted(fk.column_keys), fk.referred_table.name)
        for fk in t.foreign_key_constraints
        if len(fk.columns) == 2
    ]
    assert (sorted(["run_id", "stage"]), "review_runs") in composite_fks


def test_projects_current_stage_fks_stage_matrix():
    """PR-2 correction 2: projects.current_stage → stage_matrix.stage."""
    p = Base.metadata.tables["projects"]
    targets = {
        fk.column.table.name
        for fk in p.columns["current_stage"].foreign_keys
    }
    assert "stage_matrix" in targets


def test_system_bootstrap_state_single_row_check():
    sbs = Base.metadata.tables["system_bootstrap_state"]
    checks = [
        c.sqltext.text  # type: ignore[attr-defined]
        for c in sbs.constraints
        if type(c).__name__ == "CheckConstraint"
    ]
    assert any("id = 1" in str(sqltext) for sqltext in checks)


# ── create_all + seed via Alembic ─────────────────────────────────────────


@pytest.fixture()
def sqlite_db(tmp_path):
    """Run ``alembic upgrade head`` against a fresh SQLite file."""
    db_path = tmp_path / "pr2_schema.db"
    url = f"sqlite+aiosqlite:///{db_path.as_posix()}"
    # alembic.ini lives in backend/; run with the same cwd the tests
    # are launched from so ``script_location`` resolves correctly.
    backend_dir = pathlib.Path(__file__).resolve().parent.parent
    env = {"DATABASE_URL": url, "PATH": __import__("os").environ.get("PATH", "")}
    # Python executable: whichever one is running the tests.
    completed = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(backend_dir),
        env={**__import__("os").environ, **env},
        capture_output=True, text=True,
    )
    assert completed.returncode == 0, (
        f"alembic upgrade head failed:\n"
        f"stdout: {completed.stdout}\n"
        f"stderr: {completed.stderr}"
    )
    yield db_path
    # Alembic opens its own connection; after yield, SQLite file is
    # removed when tmp_path is cleaned up by pytest.


def test_alembic_upgrade_creates_18_tables_and_seed(sqlite_db):
    import sqlite3
    con = sqlite3.connect(str(sqlite_db))
    try:
        app_tables = {
            r[0] for r in con.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name NOT LIKE 'alembic%' "
                "AND name NOT LIKE 'sqlite_%'"
            )
        }
        assert app_tables == EXPECTED_TABLES

        # Seed check — §5.3 matrix verbatim.
        rows = con.execute(
            "SELECT stage, order_index, agent1_applicable, "
            "       agent2_av_applicable, agent2_ma_applicable "
            "FROM stage_matrix ORDER BY order_index"
        ).fetchall()
    finally:
        con.close()

    assert rows == [
        ("R0",    0, 1, 0, 0),
        ("R1",    1, 1, 1, 1),
        ("R2",    2, 1, 1, 1),
        ("FINAL", 3, 1, 1, 1),
    ]


def test_alembic_downgrade_removes_all_app_tables(sqlite_db):
    """A full upgrade → downgrade cycle must leave zero app tables."""
    backend_dir = pathlib.Path(__file__).resolve().parent.parent
    url = f"sqlite+aiosqlite:///{sqlite_db.as_posix()}"
    completed = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "base"],
        cwd=str(backend_dir),
        env={**__import__("os").environ, "DATABASE_URL": url},
        capture_output=True, text=True,
    )
    assert completed.returncode == 0, completed.stderr

    import sqlite3
    con = sqlite3.connect(str(sqlite_db))
    try:
        app_tables = {
            r[0] for r in con.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name NOT LIKE 'alembic%' "
                "AND name NOT LIKE 'sqlite_%'"
            )
        }
    finally:
        con.close()

    assert app_tables == set()


# ── Seed consistency with stages.py ────────────────────────────────────────


def test_stage_matrix_seed_matches_stages_py(sqlite_db):
    """§5.3: the seeded matrix must agree with stages.py row-for-row."""
    import sqlite3

    from app.review.stages import is_agent1_applicable, is_agent2_applicable

    con = sqlite3.connect(str(sqlite_db))
    try:
        rows = con.execute(
            "SELECT stage, agent1_applicable, agent2_av_applicable, "
            "       agent2_ma_applicable FROM stage_matrix"
        ).fetchall()
    finally:
        con.close()

    for stage, a1, av, ma in rows:
        assert bool(a1) == is_agent1_applicable(stage), f"agent1@{stage}"
        # Agent 2 AV and MA share applicability in the matrix (§5.3).
        expected_a2 = is_agent2_applicable(stage)
        assert bool(av) == expected_a2, f"agent2_av@{stage}"
        assert bool(ma) == expected_a2, f"agent2_ma@{stage}"


# ── Phase 1 unchanged ──────────────────────────────────────────────────────


def test_phase1_routes_still_registered():
    from app.main import app
    paths = {r.path for r in app.routes}
    assert "/api/reviews/preview" in paths
    assert "/health" in paths
    assert "/api/health/db" in paths  # PR-1


def test_phase1_health_route_responds():
    from app.main import app
    client = TestClient(app)
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
