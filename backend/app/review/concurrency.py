"""
Review concurrency control (Phase 1B).

Process-local asyncio.Semaphore bounding the number of concurrently executing
reviews within THIS Python process. Deployment notes:

* The semaphore is per-process. With N Uvicorn workers × M review_max_concurrent
  the system-wide ceiling is N × M.
* No cross-process coordination. REVIEW_QUEUE_FULL means "this process is
  saturated", not "the whole deployment is saturated".
* A distributed queue (Redis / MQ) is explicitly OUT of scope for Phase 1B.

Lifecycle guarantee:
    acquire_review_slot is the single acquisition path; release happens in a
    finally block regardless of outcome. Double acquisition is impossible by
    construction.
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator, Optional

from app.core.config import settings

logger = logging.getLogger(__name__)


class ReviewQueueFullError(Exception):
    """Raised when a review slot cannot be acquired within the queue timeout."""


class ServiceShuttingDownError(Exception):
    """Raised when a review slot is requested after the process has entered
    shutdown. New reviews are rejected while in-flight ones are drained."""


_semaphore: Optional[asyncio.Semaphore] = None
_shutting_down: bool = False


def is_shutting_down() -> bool:
    """True after begin_shutdown() has been called."""
    return _shutting_down


def begin_shutdown() -> None:
    """Flip the shutdown flag. acquire_review_slot will reject every new
    request from this point. In-flight reviews keep running."""
    global _shutting_down
    _shutting_down = True


def clear_shutdown_for_tests() -> None:
    """Test helper only — resets the flag to False."""
    global _shutting_down
    _shutting_down = False


def _get_semaphore() -> asyncio.Semaphore:
    """Lazy construction — asyncio.Semaphore's binding to the running loop is
    done at creation. Calling this inside the running loop is safe."""
    global _semaphore
    if _semaphore is None:
        capacity = int(getattr(settings, "review_max_concurrent", 4) or 4)
        if capacity < 1:
            capacity = 1
        _semaphore = asyncio.Semaphore(capacity)
    return _semaphore


def reset_semaphore_for_tests(capacity: int) -> asyncio.Semaphore:
    """Test helper — resets the module-level semaphore to a fresh instance of
    the given capacity. Only used by tests."""
    global _semaphore
    _semaphore = asyncio.Semaphore(capacity)
    return _semaphore


def current_capacity() -> int:
    sem = _get_semaphore()
    return sem._value  # type: ignore[attr-defined]


@asynccontextmanager
async def acquire_review_slot(
    timeout: Optional[float] = None,
) -> AsyncIterator[None]:
    """Acquire one review slot or raise ReviewQueueFullError.

    Parameters
    ----------
    timeout : float | None
        Seconds to wait for a slot before raising. Falls back to
        settings.review_queue_timeout_sec when None.
    """
    if _shutting_down:
        raise ServiceShuttingDownError(
            "Service is shutting down; new reviews are no longer accepted."
        )
    sem = _get_semaphore()
    effective_timeout = (
        float(getattr(settings, "review_queue_timeout_sec", 30.0) or 30.0)
        if timeout is None
        else float(timeout)
    )
    try:
        await asyncio.wait_for(sem.acquire(), timeout=effective_timeout)
    except asyncio.TimeoutError as exc:
        logger.info(
            "Review queue full: waited %.2fs with no slot available.",
            effective_timeout,
        )
        raise ReviewQueueFullError(
            f"Review queue is full; waited {effective_timeout:.1f}s."
        ) from exc

    try:
        yield
    finally:
        sem.release()
