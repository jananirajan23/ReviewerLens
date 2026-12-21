"""
Phase 2 PR-1 — Async session factory and FastAPI dependency.

Usage::

    from fastapi import Depends
    from sqlalchemy.ext.asyncio import AsyncSession
    from app.db.session import get_async_session

    @router.get("/phase2/example")
    async def example(session: AsyncSession = Depends(get_async_session)):
        ...

PR-1 scope
----------
The session factory and the FastAPI dependency. No repositories, no
request-scoped transactions, no SAVEPOINT management — those arrive in
later Phase 2 PRs. Phase 1 endpoints do not depend on anything here.
"""
from __future__ import annotations

import logging
from typing import AsyncGenerator, Optional

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
)

from app.db.engine import get_engine

logger = logging.getLogger(__name__)


_sessionmaker: Optional[async_sessionmaker[AsyncSession]] = None


def build_sessionmaker(
    engine: Optional[AsyncEngine] = None,
) -> async_sessionmaker[AsyncSession]:
    """Create the process-scoped ``async_sessionmaker``.

    Called once from the FastAPI lifespan after the engine is built. The
    sessionmaker is bound to the provided engine, defaulting to the
    process engine from ``app.db.engine.get_engine``.
    """
    global _sessionmaker
    if _sessionmaker is not None:
        raise RuntimeError(
            "Phase 2 sessionmaker already built; call reset_sessionmaker() "
            "first."
        )
    bound_engine = engine or get_engine()
    _sessionmaker = async_sessionmaker(
        bind=bound_engine,
        expire_on_commit=False,
        autoflush=False,
        autocommit=False,
    )
    logger.info("Phase 2 sessionmaker built.")
    return _sessionmaker


def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    """Return the process-scoped sessionmaker.

    Raises ``RuntimeError`` if ``build_sessionmaker`` has not run yet.
    """
    if _sessionmaker is None:
        raise RuntimeError(
            "Phase 2 sessionmaker not initialised. The FastAPI lifespan "
            "hook builds it on startup; use the lifespan-aware test "
            "fixtures."
        )
    return _sessionmaker


def reset_sessionmaker() -> None:
    """Drop the process-scoped sessionmaker reference.

    The lifespan shutdown hook calls this after disposing the engine.
    Tests may also call this to tear down between scenarios. Idempotent.
    """
    global _sessionmaker
    _sessionmaker = None


async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding one ``AsyncSession`` per request.

    The session is opened on entry, closed on exit, and never auto-
    committed. Handlers must call ``await session.commit()`` or
    ``await session.rollback()`` explicitly — Phase 2 PR-1 does not
    install an automatic request-scoped transaction wrapper.
    """
    sm = get_sessionmaker()
    async with sm() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
