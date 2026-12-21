"""
Phase 2 PR-1 — database-specific settings.

The authoritative source of application settings remains
``app.core.config.settings``. This module re-exports the Phase 2
database settings into a small typed namespace so the engine / session
/ alembic layers import a focused surface rather than the whole
application ``Settings`` object.

Behaviour of Phase 1 settings is unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.core.config import settings


@dataclass(frozen=True)
class DatabaseSettings:
    """Immutable snapshot of Phase 2 DB settings loaded from the central
    ``Settings`` object. Build with ``load_database_settings()``; do not
    instantiate directly."""

    url: str
    pool_size: int
    max_overflow: int
    pool_timeout_sec: float
    pool_recycle_sec: int
    pool_pre_ping: bool
    echo_sql: bool
    connect_timeout_sec: float


def load_database_settings() -> DatabaseSettings:
    """Read the Phase 2 database settings off the central ``Settings``
    object and return an immutable snapshot."""
    return DatabaseSettings(
        url=settings.database_url,
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
        pool_timeout_sec=settings.database_pool_timeout_sec,
        pool_recycle_sec=settings.database_pool_recycle_sec,
        pool_pre_ping=settings.database_pool_pre_ping,
        echo_sql=settings.database_echo_sql,
        connect_timeout_sec=settings.database_connect_timeout_sec,
    )


def database_configured() -> bool:
    """True when ``database_url`` is set to a non-empty value.

    Phase 2 PR-1 ships without requiring a live database; the lifespan
    hook uses this flag to decide whether to build the engine. Phase 1
    endpoints never read this.
    """
    return bool(settings.database_url and settings.database_url.strip())
