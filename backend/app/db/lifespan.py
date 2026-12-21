"""
Phase 2 PR-1 — FastAPI lifespan helpers for the database layer.

The Phase 1 lifespan in ``app.main`` is extended by two thin async
hooks declared here. Each hook is a no-op when ``database_url`` is
empty, which is the Phase 2 pre-rollout default — Phase 1 behaviour is
preserved verbatim in that mode.

Startup contract (per the approved design, §11.1):
    1. The application-level lifespan loads settings and logs startup.
    2. ``startup_database()`` is called BEFORE the Phase 1 orchestrator
       drain hook. It checks ``database_configured()``; if false,
       it is a no-op.

Shutdown contract (per the approved design, §11.2):
    1. ``shutdown_database()`` is called AFTER the Phase 1 drain
       (``drain_active_reviews``) has returned, so in-flight reviews
       have finished using any sessions they held.
    2. It disposes the engine and resets the sessionmaker.

PR-1 is the minimum set of hooks: no dispatcher, no reconciler, no
pending-writes worker. Those arrive in later Phase 2 PRs; adding
them WILL NOT change these two function names.
"""
from __future__ import annotations

import logging

from app.db.config import database_configured
from app.db.engine import build_engine, dispose_engine, engine_available
from app.db.session import build_sessionmaker, reset_sessionmaker

logger = logging.getLogger(__name__)


async def startup_database() -> None:
    """Build the engine and sessionmaker if a database URL is configured.

    Called from the FastAPI lifespan. Safe to call when no DB is
    configured — logs an info line and returns.
    """
    if not database_configured():
        logger.info(
            "Phase 2 database not configured (database_url is empty). "
            "Phase 1 endpoints continue to work; Phase 2 endpoints are "
            "unavailable until DATABASE_URL is set."
        )
        return
    if engine_available():
        logger.warning(
            "Phase 2 startup_database called with an engine already "
            "available; skipping rebuild."
        )
        return
    build_engine()
    build_sessionmaker()


async def shutdown_database() -> None:
    """Dispose the engine and drop the sessionmaker. Idempotent."""
    if not engine_available():
        return
    try:
        await dispose_engine()
    finally:
        reset_sessionmaker()
