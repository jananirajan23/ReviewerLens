"""
Phase 2 PR-1 — Alembic environment.

Reads the database URL from ``app.db.config`` so configuration stays
in one place (``app.core.config.settings``). Runs migrations with the
async SQLAlchemy engine so PR-1's async-only driver (``asyncpg``)
continues to work in both the app and migration contexts.

Usage from the backend/ directory::

    alembic upgrade head
    alembic revision -m "create_phase2_schema"

PR-1 does NOT ship any revisions (``versions/`` is empty). Later PRs
add revisions that create the Phase 2 schema in order.
"""
from __future__ import annotations

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy.engine import Connection

from app.db.base import Base
# Importing ``app.db.models`` registers every Phase 2 mapper against
# ``Base.metadata`` — without this, alembic autogenerate sees no
# tables and ``alembic upgrade head`` has nothing to compare against.
import app.db.models  # noqa: F401
from app.db.config import load_database_settings
from app.db.engine import build_engine, dispose_engine, engine_available

# Alembic Config object — pulls values from alembic.ini.
config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# target_metadata drives autogenerate. In PR-1 there are no ORM models
# yet, so Base.metadata is empty — autogenerate correctly reports "no
# changes" until later PRs add models.
target_metadata = Base.metadata


def _get_url() -> str:
    """Read the DATABASE URL from the application settings.

    Returns the URL string; raises if ``database_url`` is empty so the
    operator sees a clear error at ``alembic upgrade`` time rather than
    a confusing driver-level error.
    """
    settings = load_database_settings()
    if not settings.url:
        raise RuntimeError(
            "DATABASE_URL is not set. Set it in the environment or in "
            ".env before running alembic."
        )
    return settings.url


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode (SQL script only, no DB connection)."""
    context.configure(
        url=_get_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def _do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    """Run migrations in 'online' mode against the async engine."""
    # Build the application engine so migration and app paths share the
    # same connection settings. Dispose it when we're done — the engine
    # singleton in app.db.engine is a process-level resource.
    if engine_available():
        # Running inside the live app process (unlikely path, but
        # supported). Reuse the engine.
        from app.db.engine import get_engine
        engine = get_engine()
        dispose_after = False
    else:
        engine = build_engine()
        dispose_after = True

    try:
        async with engine.connect() as conn:
            await conn.run_sync(_do_run_migrations)
    finally:
        if dispose_after:
            await dispose_engine()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
