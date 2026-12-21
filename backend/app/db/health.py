"""
Phase 2 PR-1 — Database health check.

Returns a structured dict suitable for a ``GET /api/health/db`` route:

    {"status": "ok",      "driver": "postgresql+asyncpg", "latency_ms": 3.2}
    {"status": "degraded","reason": "pool full",          "latency_ms": None}
    {"status": "down",    "reason": "<error class>",      "latency_ms": None}

The function NEVER raises. A health check that raises a 500 is useless.
Status interpretation lives in the route handler (see ``app.main``).

Phase 1 endpoints never call this. The Phase 1 ``GET /health`` route is
unchanged.
"""
from __future__ import annotations

import logging
import time
from typing import Any

from sqlalchemy import text

from app.db.engine import engine_available, get_engine

logger = logging.getLogger(__name__)


# A short upper-bound on health-check query time. Real DB latency should
# be < 100 ms; anything beyond this is "degraded" even if the query
# eventually succeeds.
HEALTHY_LATENCY_CEILING_MS = 2_000.0


async def check_database_health() -> dict[str, Any]:
    """Probe the Phase 2 engine with ``SELECT 1`` and report the result.

    Returns a plain dict with ``status``, plus a ``driver`` on success or
    a ``reason`` on failure. Never raises.
    """
    if not engine_available():
        return {
            "status": "down",
            "reason": "engine_not_initialised",
            "latency_ms": None,
        }

    engine = get_engine()
    started = time.perf_counter()
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as exc:  # broad on purpose: a health check never raises
        latency_ms = (time.perf_counter() - started) * 1_000.0
        logger.warning(
            "Phase 2 database health check failed after %.1f ms: %s: %s",
            latency_ms,
            type(exc).__name__,
            exc,
        )
        return {
            "status": "down",
            "reason": type(exc).__name__,
            "latency_ms": round(latency_ms, 2),
        }

    latency_ms = (time.perf_counter() - started) * 1_000.0
    status = "ok" if latency_ms <= HEALTHY_LATENCY_CEILING_MS else "degraded"
    return {
        "status": status,
        "driver": engine.url.drivername,
        "latency_ms": round(latency_ms, 2),
    }
