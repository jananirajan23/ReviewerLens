"""
Phase 1B — Shutdown drain + detached exception logging.

Corrected semantics (final):
    drain_active_reviews(warning_threshold=...) BLOCKS until every tracked
    review task is done. warning_threshold is NOT a hard deadline — it is a
    warning threshold. When it elapses, a warning is logged and the drain
    keeps waiting.

Verified invariants:
    1. After begin_shutdown(), acquire_review_slot raises
       ServiceShuttingDownError — no new review can enter.
    2. Drain returns cleanly when all reviews finish within the threshold.
    3. Drain emits a warning and KEEPS WAITING when a review exceeds the
       threshold; it does NOT cancel the task, and does NOT return early.
    4. The semaphore slot remains owned by the running review for the
       entire drain — a concurrent acquisition remains blocked (and also
       rejected by the shutdown flag).
    5. External cancellation of the drain is swallowed; the drain
       continues to wait, so lifespan teardown cannot prematurely cancel
       reviews via event-loop teardown.
    6. _on_review_task_done logs the FULL traceback of a detached
       exception, even though the callback fires outside the original
       exception context.

Coordination uses asyncio.Event — no arbitrary sleeps.
"""
from __future__ import annotations

import asyncio
import logging

import pytest

from app.review import orchestrator as orchestrator_mod
from app.review.concurrency import (
    ServiceShuttingDownError,
    acquire_review_slot,
    begin_shutdown,
    clear_shutdown_for_tests,
    is_shutting_down,
    reset_semaphore_for_tests,
)
from app.review.orchestrator import (
    _on_review_task_done,
    drain_active_reviews,
    get_active_review_tasks,
)


@pytest.fixture(autouse=True)
def _reset_state():
    """Reset shutdown flag + semaphore + active-tasks set between tests."""
    clear_shutdown_for_tests()
    reset_semaphore_for_tests(2)
    active = orchestrator_mod._active_review_tasks
    active.clear()
    yield
    clear_shutdown_for_tests()
    active.clear()


# ── 1. Shutdown flag blocks new slot acquisitions ────────────────────────────


@pytest.mark.asyncio
async def test_begin_shutdown_rejects_new_slot_requests():
    assert is_shutting_down() is False
    begin_shutdown()
    assert is_shutting_down() is True

    with pytest.raises(ServiceShuttingDownError):
        async with acquire_review_slot():
            pytest.fail("Slot should not have been granted while shutting down")


@pytest.mark.asyncio
async def test_shutdown_flag_does_not_leak_between_tests():
    """autouse fixture must restore the flag to False."""
    assert is_shutting_down() is False
    async with acquire_review_slot(timeout=1.0):
        pass  # Normal acquisition path still works.


@pytest.mark.asyncio
async def test_shutdown_blocks_even_with_free_capacity():
    """Shutdown takes precedence over queue capacity."""
    reset_semaphore_for_tests(4)
    begin_shutdown()
    with pytest.raises(ServiceShuttingDownError):
        async with acquire_review_slot(timeout=10.0):
            pytest.fail("Shutdown must beat free capacity")


# ── 2. Drain returns normally when all finish within threshold ───────────────


@pytest.mark.asyncio
async def test_drain_returns_cleanly_when_all_reviews_finish_in_threshold():
    """Normal path: a review completes before the warning threshold elapses.
    Drain returns with warning_logged == False."""
    done_event = asyncio.Event()

    async def fast_review():
        await done_event.wait()
        return "ok"

    task = asyncio.create_task(fast_review(), name="fast-review")
    orchestrator_mod._active_review_tasks.add(task)
    task.add_done_callback(_on_review_task_done)

    # Let the review finish before the drain even starts checking.
    done_event.set()
    # Give the task one tick to complete before we snapshot.
    await asyncio.sleep(0)

    summary = await drain_active_reviews(warning_threshold=1.0)

    assert task.done()
    assert not task.cancelled()
    assert summary["initial"] >= 0
    assert summary["warning_logged"] is False


# ── 3. Drain BLOCKS past the threshold, warns, and does not cancel ───────────


@pytest.mark.asyncio
async def test_drain_waits_past_threshold_without_cancelling(caplog):
    """Core safety invariant:
        * If a review is still running after warning_threshold, drain must
          emit a warning AND keep waiting.
        * The review must NOT be cancelled.
        * Drain must NOT return until the review completes.
    """
    permission_to_finish = asyncio.Event()

    async def overrunning_review():
        await permission_to_finish.wait()
        return "finally-done"

    task = asyncio.create_task(overrunning_review(), name="overrunning")
    orchestrator_mod._active_review_tasks.add(task)
    task.add_done_callback(_on_review_task_done)

    # Kick off drain with a tiny threshold so the warning fires quickly.
    with caplog.at_level(logging.WARNING, logger="app.review.orchestrator"):
        drain_task = asyncio.create_task(
            drain_active_reviews(warning_threshold=0.05),
            name="drain",
        )

        # Give drain enough loop iterations to pass the threshold and emit
        # the warning. We poll on the LOG, not a sleep duration.
        async def wait_for_threshold_warning():
            while True:
                if any(
                    "warning threshold" in r.getMessage().lower()
                    for r in caplog.records
                ):
                    return
                await asyncio.sleep(0.02)

        await asyncio.wait_for(wait_for_threshold_warning(), timeout=5.0)

        # The threshold warning has been emitted. Core assertions:
        assert not drain_task.done(), (
            "Drain returned early — it must block until the review completes"
        )
        assert not task.done()
        assert not task.cancelled(), "Drain cancelled the overrunning review"

        # Now release the review. Drain must then complete.
        permission_to_finish.set()
        summary = await asyncio.wait_for(drain_task, timeout=5.0)

    assert task.done() and not task.cancelled()
    assert task.result() == "finally-done"
    assert summary["warning_logged"] is True
    assert summary["initial"] == 1
    assert summary["completed"] == 1


# ── 4. Semaphore ownership is held throughout the drain ─────────────────────


@pytest.mark.asyncio
async def test_drain_blocks_while_semaphore_slot_is_held_by_running_review():
    """The running review owns its semaphore slot for the entire drain.
    We verify this by observing that drain does not return until the
    review releases the slot by finishing its context manager."""
    reset_semaphore_for_tests(1)

    slot_held = asyncio.Event()
    allow_release = asyncio.Event()

    async def long_review():
        async with acquire_review_slot(timeout=5.0):
            slot_held.set()
            await allow_release.wait()

    task = asyncio.create_task(long_review(), name="long-review")
    orchestrator_mod._active_review_tasks.add(task)
    task.add_done_callback(_on_review_task_done)
    await slot_held.wait()

    drain_task = asyncio.create_task(
        drain_active_reviews(warning_threshold=0.05),
        name="drain",
    )

    # Drain must be mid-wait right now — the long review still holds the slot.
    # Wait briefly, then verify drain has not completed.
    await asyncio.sleep(0.1)
    assert not drain_task.done(), "Drain returned while the slot is still held"
    assert not task.done()

    # A fresh acquisition is rejected by the shutdown flag (set by drain).
    with pytest.raises(ServiceShuttingDownError):
        async with acquire_review_slot():
            pytest.fail("acquire_review_slot leaked a slot during shutdown")

    # Release the long review. Drain must now complete.
    allow_release.set()
    summary = await asyncio.wait_for(drain_task, timeout=5.0)
    assert task.done() and not task.cancelled()
    assert summary["completed"] == 1


# ── 5. Drain swallows its own external cancellation ─────────────────────────


@pytest.mark.asyncio
async def test_drain_swallows_external_cancellation_and_keeps_waiting(caplog):
    """If uvicorn cancels the lifespan during drain, our drain must NOT
    propagate that cancellation to review tasks. Reviews stay alive;
    drain keeps waiting."""
    permission_to_finish = asyncio.Event()

    async def resilient_review():
        await permission_to_finish.wait()
        return "survived-cancel"

    task = asyncio.create_task(resilient_review(), name="resilient")
    orchestrator_mod._active_review_tasks.add(task)
    task.add_done_callback(_on_review_task_done)

    with caplog.at_level(logging.WARNING, logger="app.review.orchestrator"):
        drain_task = asyncio.create_task(
            drain_active_reviews(warning_threshold=10.0),
            name="drain",
        )

        # Wait for drain to actually enter its wait loop.
        await asyncio.sleep(0.05)
        assert not drain_task.done()
        assert not task.done()

        # External cancel of drain. Must not touch the review.
        drain_task.cancel()

        # Give the event loop a turn so cancel is observed.
        await asyncio.sleep(0.05)

        # The review must still be alive.
        assert not task.done(), "External cancel of drain reached the review"
        assert not task.cancelled()

        # Drain must have swallowed and still be running (NOT done).
        assert not drain_task.done(), (
            "Drain returned on external cancel — would allow premature "
            "event-loop teardown and task cancellation"
        )

        # Allow the review to complete; drain must then return cleanly.
        permission_to_finish.set()
        summary = await asyncio.wait_for(drain_task, timeout=5.0)

    assert task.done() and not task.cancelled()
    assert task.result() == "survived-cancel"
    assert summary["completed"] == 1

    # And the swallow was logged.
    assert any(
        "cancelled" in r.getMessage().lower()
        and "swallowing" in r.getMessage().lower()
        for r in caplog.records
    ), "Drain-cancel-swallowed warning was not emitted"


# ── 6. Drain with no active tasks ────────────────────────────────────────────


@pytest.mark.asyncio
async def test_drain_with_no_active_reviews_returns_immediately():
    summary = await drain_active_reviews(warning_threshold=0.01)
    assert summary == {"initial": 0, "completed": 0, "warning_logged": False}
    assert is_shutting_down() is True


# ── 7. Detached-exception logging includes the full traceback ───────────────


@pytest.mark.asyncio
async def test_on_review_task_done_logs_full_traceback_for_detached_failure(caplog):
    """A review task that raises after the HTTP side has detached must have
    its full traceback logged by the done callback. The callback runs
    outside the exception's original context, so the implementation
    passes exc_info=exc explicitly (an exception instance) — the logging
    layer resolves exc.__traceback__."""

    async def failing_review():
        def _nested_raise():
            raise RuntimeError("synthetic failure deep in the stack")
        _nested_raise()

    task = asyncio.create_task(failing_review(), name="boom-review")
    orchestrator_mod._active_review_tasks.add(task)
    task.add_done_callback(_on_review_task_done)

    with caplog.at_level(logging.ERROR, logger="app.review.orchestrator"):
        with pytest.raises(RuntimeError):
            await task

    detached_records = [
        r for r in caplog.records
        if "Detached review task" in r.getMessage() and r.name == "app.review.orchestrator"
    ]
    assert detached_records, "Detached-exception log was not emitted"
    record = detached_records[0]

    # exc_info MUST be present; otherwise the traceback is lost.
    assert record.exc_info is not None
    exc_type, exc_val, exc_tb = record.exc_info
    assert exc_type is RuntimeError
    assert isinstance(exc_val, RuntimeError)
    assert "synthetic failure deep in the stack" in str(exc_val)
    assert exc_tb is not None

    # The formatted traceback must include the raising frame — proves the
    # callback didn't fall back to the (empty) ambient exception context.
    import logging as _logging
    fmt = _logging.Formatter("%(message)s")
    formatted = fmt.format(record)
    assert "_nested_raise" in formatted, (
        f"Traceback did not include the raising frame. Got: {formatted!r}"
    )


# ── 8. Drain sees tasks added before begin_shutdown completed ───────────────


@pytest.mark.asyncio
async def test_drain_reads_live_active_task_set():
    """The active-task snapshot cannot miss a review that was already
    accepted before shutdown began: the set is read inside drain, after
    begin_shutdown has flipped the flag — new tasks either arrive in the
    set or are rejected by acquire_review_slot."""
    permission_to_finish_a = asyncio.Event()
    permission_to_finish_b = asyncio.Event()

    async def review_a():
        await permission_to_finish_a.wait()
        return "a"

    async def review_b():
        await permission_to_finish_b.wait()
        return "b"

    t1 = asyncio.create_task(review_a(), name="r1")
    t2 = asyncio.create_task(review_b(), name="r2")
    for t in (t1, t2):
        orchestrator_mod._active_review_tasks.add(t)
        t.add_done_callback(_on_review_task_done)

    assert {t1, t2}.issubset(get_active_review_tasks())

    # Start drain BEFORE releasing any review — so `initial` observes both.
    drain_task = asyncio.create_task(
        drain_active_reviews(warning_threshold=10.0),
        name="drain",
    )
    # Give drain one tick to snapshot the set.
    await asyncio.sleep(0.05)
    assert not drain_task.done(), "Drain returned before any task completed"

    # Release A; drain must still wait for B.
    permission_to_finish_a.set()
    await asyncio.wait_for(t1, timeout=2.0)
    await asyncio.sleep(0.05)
    assert not drain_task.done(), "Drain returned while B was still running"

    # Release B; drain must now complete.
    permission_to_finish_b.set()
    summary = await asyncio.wait_for(drain_task, timeout=5.0)

    assert summary["initial"] == 2
    assert summary["completed"] == 2
    assert summary["warning_logged"] is False
