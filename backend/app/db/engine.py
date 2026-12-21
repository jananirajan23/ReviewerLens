"""
Phase 2 PR-1 — Async SQLAlchemy engine factory and process-level
registry.

The engine is **process-scoped**: one ``AsyncEngine`` per OS process
backs the whole application. The FastAPI lifespan in ``app.main``
owns its creation and disposal; nothing else should call
``build_engine`` or ``dispose_engine``.

PR-1 scope
----------
Only the engine lifecycle. No session dependency (see
``app.db.session``), no ORM models (future PRs), no migration
automation (see ``backend/alembic/``).

This module is import-safe on a fresh process: importing it does **not**
touch the database, read settings, or open a connection.
"""
from __future__ import annotations

import logging
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.db.config import DatabaseSettings, load_database_settings

logger = logging.getLogger(__name__)

# Process-scoped singleton. ``None`` until the lifespan hook builds it.
_engine: Optional[AsyncEngine] = None


def build_engine(settings: Optional[DatabaseSettings] = None) -> AsyncEngine:
    """Create an ``AsyncEngine`` from Phase 2 database settings.

    Raises ``RuntimeError`` if the global engine is already built — the
    lifespan hook is the only caller; a second call indicates a lifecycle
    bug.
    """
    global _engine
    if _engine is not None:
        raise RuntimeError(
            "Phase 2 engine already built; call dispose_engine() first."
        )
    settings = settings or load_database_settings()
    if not settings.url:
        raise RuntimeError(
            "Phase 2 database_url is empty; the lifespan hook should not "
            "have called build_engine() when database_configured() is False."
        )
    connect_args: dict = {}
    engine_kwargs: dict = {
        "echo": settings.echo_sql,
        "future": True,
    }
    # QueuePool kwargs (pool_size / max_overflow / pool_timeout) apply
    # only to drivers that use a real connection pool. SQLite under
    # aiosqlite uses StaticPool and rejects them. asyncpg does use
    # QueuePool, so this branch is the production path.
    if settings.url.startswith("postgresql+asyncpg"):
        connect_args["timeout"] = settings.connect_timeout_sec
        engine_kwargs.update(
            pool_size=settings.pool_size,
            max_overflow=settings.max_overflow,
            pool_timeout=settings.pool_timeout_sec,
            pool_recycle=settings.pool_recycle_sec,
            pool_pre_ping=settings.pool_pre_ping,
        )
    _engine = create_async_engine(
        settings.url,
        connect_args=connect_args,
        **engine_kwargs,
    )
    logger.info(
        "Phase 2 engine built: pool_size=%d, max_overflow=%d, "
        "pre_ping=%s, recycle=%ds",
        settings.pool_size,
        settings.max_overflow,
        settings.pool_pre_ping,
        settings.pool_recycle_sec,
    )
    return _engine


def get_engine() -> AsyncEngine:
    """Return the process-scoped engine.

    Raises ``RuntimeError`` if the lifespan hook has not built one yet
    (e.g. a Phase 2 endpoint was called before startup finished, or
    in a test that forgot the lifespan fixture).
    """
    if _engine is None:
        raise RuntimeError(
            "Phase 2 engine not initialised. The FastAPI lifespan hook "
            "builds it on startup; use the lifespan-aware test fixtures."
        )
    return _engine


def engine_available() -> bool:
    """True when ``build_engine`` has run successfully and the engine
    has not been disposed. Phase 1 endpoints never check this."""
    return _engine is not None


async def dispose_engine() -> None:
    """Close every pooled connection and drop the singleton.

    Idempotent — a second call after disposal is a no-op. Only the
    FastAPI lifespan hook should call this.
    """
    global _engine
    if _engine is None:
        return
    engine = _engine
    _engine = None
    await engine.dispose()
    logger.info("Phase 2 engine disposed.")
