"""Concurrency + semaphore lifecycle (Phase 1B)."""
from __future__ import annotations

import asyncio

import pytest

from app.review.concurrency import (
    ReviewQueueFullError,
    acquire_review_slot,
    reset_semaphore_for_tests,
)


@pytest.mark.asyncio
async def test_single_slot_runs_in_order():
    reset_semaphore_for_tests(1)
    order: list[str] = []

    async def task(name: str, delay: float):
        async with acquire_review_slot(timeout=1.0):
            order.append(f"start:{name}")
            await asyncio.sleep(delay)
            order.append(f"end:{name}")

    await asyncio.gather(task("a", 0.05), task("b", 0.05))
    # With capacity 1, the two tasks are forced to serialise: b cannot start
    # until a has ended.
    a_end = order.index("end:a")
    b_start = order.index("start:b")
    assert a_end < b_start


@pytest.mark.asyncio
async def test_timeout_raises_review_queue_full():
    reset_semaphore_for_tests(1)

    # Hold the only slot in a background task.
    holder_can_release = asyncio.Event()

    async def holder():
        async with acquire_review_slot(timeout=1.0):
            await holder_can_release.wait()

    h = asyncio.create_task(holder())
    await asyncio.sleep(0.05)  # ensure holder has the slot

    with pytest.raises(ReviewQueueFullError):
        async with acquire_review_slot(timeout=0.1):
            pytest.fail("should never enter")

    holder_can_release.set()
    await h


@pytest.mark.asyncio
async def test_slot_released_after_normal_exit():
    reset_semaphore_for_tests(1)
    async with acquire_review_slot(timeout=1.0):
        pass
    # Slot is free again; next acquire doesn't block.
    async with acquire_review_slot(timeout=0.1):
        pass


@pytest.mark.asyncio
async def test_slot_released_after_exception():
    reset_semaphore_for_tests(1)
    with pytest.raises(RuntimeError, match="deliberate"):
        async with acquire_review_slot(timeout=1.0):
            raise RuntimeError("deliberate")
    # Slot is free again.
    async with acquire_review_slot(timeout=0.1):
        pass


@pytest.mark.asyncio
async def test_capacity_respected_with_multiple_tasks():
    reset_semaphore_for_tests(2)
    active = 0
    peak = 0
    lock = asyncio.Lock()

    async def task():
        nonlocal active, peak
        async with acquire_review_slot(timeout=2.0):
            async with lock:
                active += 1
                peak = max(peak, active)
            await asyncio.sleep(0.05)
            async with lock:
                active -= 1

    await asyncio.gather(*(task() for _ in range(6)))
    assert peak == 2
