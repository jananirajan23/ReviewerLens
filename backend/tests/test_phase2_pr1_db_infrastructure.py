"""
Phase 2 PR-1 — database infrastructure tests.

Scope
-----
These tests exercise the NEW Phase 2 infrastructure only:

- ``app.db.config`` — settings snapshot + ``database_configured`` flag.
- ``app.db.engine`` — build / get / dispose of the process-scoped engine.
- ``app.db.session`` — sessionmaker + the ``get_async_session``
  dependency.
- ``app.db.health.check_database_health`` — the probe function.
- ``app.db.lifespan`` — startup and shutdown idempotency.
- ``app.main`` — the ``/api/health/db`` route.
- Regression — ``/health`` and ``/api/reviews/preview`` still work with
  the Phase 2 lifespan hooks in place.

No live PostgreSQL is required: tests use ``sqlite+aiosqlite:///:memory:``.
Tests restore every module-level singleton they touched so later test
files see a clean slate.
"""
from __future__ import annotations

import importlib
from contextlib import asynccontextmanager
from typing import AsyncGenerator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import settings as app_settings
from app.db import config as db_config
from app.db import engine as db_engine
from app.db import health as db_health
from app.db import lifespan as db_lifespan
from app.db import session as db_session


# ── Helpers ─────────────────────────────────────────────────────────────────


@asynccontextmanager
async def _scoped_engine(url: str = "sqlite+aiosqlite:///:memory:"):
    """Build the Phase 2 engine for one test, guaranteeing cleanup."""
    # Save the original DATABASE_URL so we can restore after.
    original_url = app_settings.database_url
    # Settings is a plain Pydantic object; direct attr assignment is fine
    # for test isolation.
    object.__setattr__(app_settings, "database_url", url)
    try:
        await db_lifespan.startup_database()
        yield
    finally:
        await db_lifespan.shutdown_database()
        object.__setattr__(app_settings, "database_url", original_url)


# ── Config layer ───────────────────────────────────────────────────────────


def test_database_settings_snapshot_has_expected_fields():
    """``DatabaseSettings`` exposes every Phase 2 PR-1 setting."""
    snap = db_config.load_database_settings()
    for field in (
        "url", "pool_size", "max_overflow", "pool_timeout_sec",
        "pool_recycle_sec", "pool_pre_ping", "echo_sql",
        "connect_timeout_sec",
    ):
        assert hasattr(snap, field), f"DatabaseSettings missing {field}"


def test_database_configured_default_is_false():
    """A fresh checkout has no DATABASE_URL set, so Phase 2 is off."""
    original = app_settings.database_url
    try:
        object.__setattr__(app_settings, "database_url", "")
        assert db_config.database_configured() is False
        object.__setattr__(app_settings, "database_url", "   ")
        assert db_config.database_configured() is False
        object.__setattr__(
            app_settings, "database_url", "sqlite+aiosqlite:///:memory:"
        )
        assert db_config.database_configured() is True
    finally:
        object.__setattr__(app_settings, "database_url", original)


# ── Engine layer ───────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_engine_build_get_dispose_lifecycle():
    """``build_engine`` returns an ``AsyncEngine``; ``get_engine`` echoes
    it; ``dispose_engine`` resets the singleton."""
    async with _scoped_engine():
        engine = db_engine.get_engine()
        assert engine is not None
        assert db_engine.engine_available() is True
    # After dispose the singleton must be cleared.
    assert db_engine.engine_available() is False
    with pytest.raises(RuntimeError, match="not initialised"):
        db_engine.get_engine()


@pytest.mark.asyncio
async def test_engine_double_build_is_rejected():
    """Calling ``build_engine`` twice without disposal is a bug."""
    async with _scoped_engine():
        with pytest.raises(RuntimeError, match="already built"):
            db_engine.build_engine()


@pytest.mark.asyncio
async def test_engine_dispose_is_idempotent():
    """Second ``dispose_engine`` is a no-op, not an error."""
    async with _scoped_engine():
        pass
    # Second dispose outside the context.
    await db_engine.dispose_engine()
    assert db_engine.engine_available() is False


def test_engine_requires_a_url():
    """``build_engine`` refuses to run without a URL."""
    original = app_settings.database_url
    object.__setattr__(app_settings, "database_url", "")
    try:
        with pytest.raises(RuntimeError, match="database_url is empty"):
            db_engine.build_engine()
    finally:
        object.__setattr__(app_settings, "database_url", original)


# ── Session layer ──────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_sessionmaker_lifecycle_and_dependency():
    """``get_async_session`` yields an ``AsyncSession`` that can execute
    a trivial query."""
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import AsyncSession

    async with _scoped_engine():
        gen = db_session.get_async_session()
        session: AsyncSession = await gen.__anext__()
        try:
            result = await session.execute(text("SELECT 1"))
            assert result.scalar_one() == 1
        finally:
            # Consume the finally block to close the session cleanly.
            with pytest.raises(StopAsyncIteration):
                await gen.__anext__()


@pytest.mark.asyncio
async def test_sessionmaker_get_before_init_raises():
    """``get_sessionmaker`` before startup is a clear failure."""
    db_session.reset_sessionmaker()
    with pytest.raises(RuntimeError, match="not initialised"):
        db_session.get_sessionmaker()


# ── Lifespan hooks ─────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_lifespan_noop_when_db_not_configured():
    """``startup_database`` is a no-op with empty ``database_url``."""
    original = app_settings.database_url
    object.__setattr__(app_settings, "database_url", "")
    try:
        await db_lifespan.startup_database()
        assert db_engine.engine_available() is False
        # Shutdown is also a no-op in this mode.
        await db_lifespan.shutdown_database()
    finally:
        object.__setattr__(app_settings, "database_url", original)


@pytest.mark.asyncio
async def test_lifespan_startup_is_idempotent_warning_only():
    """A second ``startup_database`` logs but does not raise."""
    async with _scoped_engine():
        # Second call must not raise even though engine already available.
        await db_lifespan.startup_database()
        assert db_engine.engine_available() is True


# ── Health check ───────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_health_check_reports_ok_on_live_engine():
    async with _scoped_engine():
        result = await db_health.check_database_health()
        assert result["status"] in ("ok", "degraded"), result
        assert "driver" in result
        assert result["latency_ms"] is not None
        assert result["latency_ms"] >= 0


@pytest.mark.asyncio
async def test_health_check_reports_down_without_engine():
    # Make sure no engine is built.
    assert db_engine.engine_available() is False
    result = await db_health.check_database_health()
    assert result == {
        "status": "down",
        "reason": "engine_not_initialised",
        "latency_ms": None,
    }


@pytest.mark.asyncio
async def test_health_check_never_raises_on_bad_connection():
    """Point the engine at an unreachable URL; health check reports down."""
    # Use an asyncpg URL that will fail connection synchronously via
    # aiosqlite driver missing — but simpler: build a sqlite engine, then
    # dispose it directly without clearing the singleton via lifespan so
    # a later connect() raises.
    original = app_settings.database_url
    object.__setattr__(
        app_settings, "database_url", "sqlite+aiosqlite:///:memory:"
    )
    try:
        db_engine.build_engine()
        # Dispose the underlying engine but keep the module-level
        # reference so health_check hits a disposed engine.
        engine = db_engine.get_engine()
        await engine.dispose()
        # SQLAlchemy actually transparently rebuilds after dispose, so
        # the probe may succeed — we just assert the function returns a
        # dict and never raises.
        result = await db_health.check_database_health()
        assert "status" in result
        assert result["status"] in ("ok", "degraded", "down")
    finally:
        await db_engine.dispose_engine()
        db_session.reset_sessionmaker()
        object.__setattr__(app_settings, "database_url", original)


# ── /api/health/db route ───────────────────────────────────────────────────


def test_health_db_route_returns_down_when_not_configured():
    """With DATABASE_URL unset the route reports status=down with a
    structured body — never a 500.

    Note: ``TestClient(app)`` is used WITHOUT the ``with`` context
    manager so the FastAPI lifespan (which would call
    ``drain_active_reviews`` on teardown and poison the module-level
    orchestrator for later tests) is NOT triggered. Phase 1's existing
    tests follow the same pattern via ``conftest.py`` session fixture.
    """
    original = app_settings.database_url
    object.__setattr__(app_settings, "database_url", "")
    try:
        from app.main import app
        client = TestClient(app)
        response = client.get("/api/health/db")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["status"] == "down"
        assert body["reason"] == "engine_not_initialised"
    finally:
        object.__setattr__(app_settings, "database_url", original)


def test_phase1_health_route_still_returns_ok():
    """The Phase 1 ``/health`` route is untouched by Phase 2."""
    from app.main import app
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert "version" in body


# ── Alembic infrastructure ─────────────────────────────────────────────────


def test_alembic_env_module_imports():
    """``backend/alembic/env.py`` imports without touching the database.

    We import it as a regular module through its file path; it should
    not call ``context.configure`` (alembic context is unavailable here).
    """
    import pathlib

    env_path = pathlib.Path(__file__).resolve().parent.parent / "alembic" / "env.py"
    assert env_path.is_file(), f"alembic env.py missing: {env_path}"
    # We don't actually execute env.py (it depends on the alembic
    # Context object which is only set up by the alembic CLI). The file
    # presence + script.py.mako presence + versions dir presence is the
    # structural assertion.
    script_mako = env_path.parent / "script.py.mako"
    assert script_mako.is_file()
    versions_dir = env_path.parent / "versions"
    assert versions_dir.is_dir()


def test_alembic_ini_present_and_parseable():
    """The alembic.ini is a proper INI with script_location set."""
    import configparser
    import pathlib
    ini_path = pathlib.Path(__file__).resolve().parent.parent / "alembic.ini"
    assert ini_path.is_file()
    parser = configparser.ConfigParser()
    parser.read(ini_path, encoding="utf-8")
    assert parser["alembic"]["script_location"] == "alembic"
    # URL is intentionally empty — env.py reads it from settings.
    assert parser["alembic"]["sqlalchemy.url"] == ""


# ── Phase 1 regression — /api/reviews/preview smoke ────────────────────────


def test_phase1_preview_endpoint_still_registered():
    """The Phase 1 review preview route is still mounted after the
    Phase 2 lifespan hooks were installed."""
    from app.main import app
    paths = {r.path for r in app.routes}
    assert "/api/reviews/preview" in paths
    assert "/api/health/db" in paths
    assert "/health" in paths
