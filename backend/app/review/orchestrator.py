"""
Review orchestrator — Phase 1B.

Lifecycle guarantees:
    * One SharedDocument per review (text extraction runs exactly once).
    * Three fresh LLMClient instances per review (one per runner).
    * Semaphore slot held for the ENTIRE active-review window — not just the
      HTTP request lifetime.
    * HTTP cancellation detaches the observer; the background review task
      continues to completion and releases its slot and clients only after
      all worker threads have returned.
    * Detached task exceptions are retrieved and logged via a done callback.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional, Set

from app.core.config import settings
from app.review.combined_result import build_combined_result
from app.review.concurrency import acquire_review_slot, begin_shutdown
from app.review.llm_client_factory import (
    ReviewLLMClients,
    build_clients_for_run,
    close_review_clients,
)
from app.review.overrides import ReviewOverrides
from app.review.run_status import AgentRunStatus
from app.review.shared_document import SharedDocument
from app.review.stages import ReviewStage
from app.review.agent1_runner import run_agent1
from app.review.agent2_runner import run_agent2
from app.schemas.review import (
    Agent1RunOutcome,
    Agent2RunOutcome,
    Agent2SubStageOutcome,
    CombinedReviewResult,
)

logger = logging.getLogger(__name__)


# Module-level strong-reference set — prevents GC of detached background tasks.
_active_review_tasks: Set[asyncio.Task] = set()


def get_active_review_tasks() -> Set[asyncio.Task]:
    """Expose the live set for shutdown drain. Returns a shared reference."""
    return _active_review_tasks


async def drain_active_reviews(
    warning_threshold: Optional[float] = None,
) -> dict:
    """Graceful shutdown drain.

    This function MUST NOT return until every tracked review task has
    completed. ``warning_threshold`` is a WARNING threshold, not a hard
    deadline: if any review is still running after it elapses, we log a
    warning and KEEP WAITING. We never cancel review tasks, and we never
    propagate a cancellation of ourselves to them.

    Why: returning early would let the FastAPI lifespan complete, which
    in turn lets the asyncio event loop tear down. Loop teardown cancels
    every still-pending task, which would wake ``_execute_review`` from
    its ``await asyncio.gather(...)`` and run its ``finally`` cleanup
    (closing LLM clients, releasing the semaphore slot) while the
    underlying ``asyncio.to_thread`` worker threads are STILL RUNNING
    against those clients. That is exactly the invariant Phase 1B must
    preserve. We therefore block the lifespan return until every tracked
    task is done.

    Known limitation: a permanently hung worker thread (e.g. a Groq call
    that neither returns nor raises) will make this wait indefinitely.
    This is an intentional safety trade-off for the in-process Phase 1B
    implementation; the process host's forced termination (SIGKILL /
    container OOM / power loss) is the only escape hatch, and in that
    case the OS reclaims sockets at the process boundary.

    Returns a summary dict:
        {
            "initial":        int  # tracked tasks at start of drain
            "completed":      int  # tasks finished by return time
            "warning_logged": bool # True if threshold was exceeded
        }
    """
    if warning_threshold is None:
        warning_threshold = float(
            getattr(settings, "review_shutdown_timeout_sec", 30.0) or 30.0
        )

    # Flip the flag FIRST so no new reviews can enter while we snapshot.
    # New tasks could still be created between create_task() and the
    # set.add() call in run_review, but that pair runs on one event-loop
    # tick with no await between them, so once begin_shutdown() returns,
    # every task that reached run_review has either been added to the
    # set OR will raise ServiceShuttingDownError as soon as it awaits
    # acquire_review_slot. In both cases the set snapshot inside the
    # loop below will observe the task before it completes cleanup.
    begin_shutdown()

    initial = {t for t in _active_review_tasks if not t.done()}
    if not initial:
        logger.info("Shutdown drain: no active reviews.")
        return {"initial": 0, "completed": 0, "warning_logged": False}

    logger.info(
        "Shutdown drain: waiting for %d active review(s); warning threshold %.1fs.",
        len(initial), warning_threshold,
    )

    loop = asyncio.get_event_loop()
    deadline = loop.time() + warning_threshold
    warning_logged = False

    while True:
        active = {t for t in _active_review_tasks if not t.done()}
        if not active:
            level = "info" if not warning_logged else "warning"
            getattr(logger, level)(
                "Shutdown drain: all reviews completed. %s",
                "(after extended wait past warning threshold)" if warning_logged else "",
            )
            final_done = sum(1 for t in initial if t.done())
            return {
                "initial":        len(initial),
                "completed":      final_done,
                "warning_logged": warning_logged,
            }

        if not warning_logged and loop.time() >= deadline:
            names = ", ".join(sorted(t.get_name() for t in active))
            logger.warning(
                "Shutdown drain: %d review(s) still running after %.1fs warning "
                "threshold; continuing to wait. Reviews are NOT cancelled. A "
                "permanently hung worker can block shutdown indefinitely — "
                "this is an intentional trade-off for the in-process "
                "implementation. Pending review(s): %s",
                len(active), warning_threshold, names,
            )
            warning_logged = True

        # asyncio.wait does NOT cancel the tasks in `active`, whether on
        # its own timeout or on its own cancellation. We still swallow a
        # cancellation of ourselves and continue, so uvicorn's graceful-
        # shutdown cancel cannot shorten the drain and cause premature
        # cleanup of in-flight reviews.
        try:
            await asyncio.wait(
                active, timeout=0.5, return_when=asyncio.FIRST_COMPLETED,
            )
        except asyncio.CancelledError:
            # Python 3.11+: uncancel so the next await isn't immediately
            # re-cancelled.
            current = asyncio.current_task()
            if current is not None and hasattr(current, "uncancel"):
                try:
                    current.uncancel()
                except Exception:
                    pass
            logger.warning(
                "Shutdown drain received CancelledError; swallowing and "
                "continuing to wait (reviews remain uncancelled)."
            )


# ── Public entry point ───────────────────────────────────────────────────────


async def run_review(
    pdf_bytes: bytes,
    filename: str,
    stage: ReviewStage,
    overrides: Optional[ReviewOverrides] = None,
) -> CombinedReviewResult:
    """HTTP-facing entry. The actual review runs as a shielded background
    task that outlives this coroutine's cancellation.
    """
    overrides = overrides or ReviewOverrides()
    task = asyncio.create_task(
        _execute_review(pdf_bytes, filename, stage, overrides),
        name=f"review:{filename}",
    )
    _active_review_tasks.add(task)
    task.add_done_callback(_on_review_task_done)

    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        logger.info(
            "HTTP request for %s cancelled; review task %s continues in background",
            filename, task.get_name(),
        )
        raise


# ── Internal ─────────────────────────────────────────────────────────────────


async def _execute_review(
    pdf_bytes: bytes,
    filename: str,
    stage: ReviewStage,
    overrides: ReviewOverrides,
) -> CombinedReviewResult:
    """The review's full lifecycle. Owned by the background task; NOT
    cancelled when the HTTP client disconnects.

    Slot acquisition can still be cancelled by its own timeout, in which
    case no slot was ever taken and no clients are built.
    """
    async with acquire_review_slot():
        clients: ReviewLLMClients = build_clients_for_run()
        try:
            shared = await asyncio.to_thread(
                SharedDocument.build,
                pdf_bytes,
                filename,
                overrides,
                clients.agent1,
            )

            a1_task = asyncio.create_task(
                run_agent1(shared, stage, clients.agent1),
                name="agent1-runner",
            )
            a2_task = asyncio.create_task(
                run_agent2(shared, stage, clients.av, clients.ma),
                name="agent2-runner",
            )

            a1_raw, a2_raw = await asyncio.gather(
                a1_task, a2_task, return_exceptions=True,
            )
            agent1_outcome = _coerce_agent1_outcome(a1_raw)
            agent2_outcome = _coerce_agent2_outcome(a2_raw)

            return build_combined_result(
                stage=stage,
                filename=filename,
                shared=shared,
                agent1=agent1_outcome,
                agent2=agent2_outcome,
            )
        finally:
            # Workers have all returned at this point (gather above waited for
            # both; Agent 2's inner gather waited for AV and MA).
            close_review_clients(clients)


# ── Done-callback ────────────────────────────────────────────────────────────


def _on_review_task_done(task: asyncio.Task) -> None:
    """Drop from the strong-ref set and retrieve/log any exception so that
    detached failures are not silently swallowed."""
    _active_review_tasks.discard(task)
    if task.cancelled():
        logger.info("Review task %s was cancelled", task.get_name())
        return
    exc = task.exception()
    if exc is not None:
        logger.exception(
            "Detached review task %s failed: %s",
            task.get_name(), exc, exc_info=exc,
        )


# ── Outcome coercion ─────────────────────────────────────────────────────────


def _coerce_agent1_outcome(value) -> Agent1RunOutcome:
    if isinstance(value, Agent1RunOutcome):
        return value
    if isinstance(value, BaseException):
        logger.exception("Agent 1 task raised: %s", value, exc_info=value)
        return Agent1RunOutcome(
            status=AgentRunStatus.FAILED,
            reason=f"{type(value).__name__}: {value}",
        )
    return Agent1RunOutcome(
        status=AgentRunStatus.FAILED,
        reason=f"Unexpected agent1 return type: {type(value).__name__}",
    )


def _coerce_agent2_outcome(value) -> Agent2RunOutcome:
    if isinstance(value, Agent2RunOutcome):
        return value
    if isinstance(value, BaseException):
        logger.exception("Agent 2 task raised: %s", value, exc_info=value)
        failed = Agent2SubStageOutcome(
            name="unknown", status=AgentRunStatus.FAILED,
            reason=f"{type(value).__name__}: {value}",
        )
        return Agent2RunOutcome(
            status=AgentRunStatus.FAILED,
            av=failed.model_copy(update={"name": "AV"}),
            ma=failed.model_copy(update={"name": "MA"}),
        )
    na = AgentRunStatus.FAILED
    return Agent2RunOutcome(
        status=na,
        av=Agent2SubStageOutcome(
            name="AV", status=na,
            reason=f"Unexpected agent2 return type: {type(value).__name__}",
        ),
        ma=Agent2SubStageOutcome(
            name="MA", status=na,
            reason=f"Unexpected agent2 return type: {type(value).__name__}",
        ),
    )
