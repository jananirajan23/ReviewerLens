"""Executes queued reviews with the Phase 1 orchestrator (design §4.8a, §6.5).

``review_runs`` is the durable queue. The dispatcher claims queued runs, and
each claimed run gets its own task and its own database connection, which
holds a session-level advisory lock until the result is stored.
"""
from __future__ import annotations

import asyncio
import logging
import os
import secrets
import socket
import uuid
from datetime import timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from app.core.config import settings
from app.db.engine import get_engine
from app.db.models import ReviewRun, RunClaim, Submission
from app.persistence import pending_writes, storage
from app.persistence.results import OwnershipLost, persist_completion, persist_failure
from app.review.concurrency import ReviewQueueFullError, ServiceShuttingDownError, is_shutting_down
from app.persistence.architecture_check import VERSION as ARCHITECTURE_VERSION
from app.persistence.background import run_review
from app.review.overrides import ReviewOverrides
from app.review.stages import ReviewStage
from app.services.pdf_ingestion import DocumentIngestionError

logger = logging.getLogger(__name__)

LEASE_TTL = timedelta(seconds=60)
HEARTBEAT_SEC = 15.0
POLL_SEC = 3.0


def _advisory_key(run_id: uuid.UUID):
    return func.hashtextextended(str(run_id), 0)


class ReviewWorker:
    def __init__(self) -> None:
        self.worker_id = f"{socket.gethostname()}:{os.getpid()}:{secrets.token_hex(4)}"
        self._tasks: dict[uuid.UUID, asyncio.Task] = {}
        self._wake = asyncio.Event()
        self._dispatcher: asyncio.Task | None = None

    @property
    def active_runs(self) -> set[uuid.UUID]:
        return set(self._tasks)

    # ── Lifecycle ────────────────────────────────────────────────────────────

    def start(self) -> None:
        self._dispatcher = asyncio.create_task(self._dispatch_loop(), name="review-dispatcher")

    def wake(self) -> None:
        """Skip the poll delay after a submission. Losing this is harmless."""
        self._wake.set()

    async def stop_dispatcher(self) -> None:
        if self._dispatcher is None:
            return
        self._dispatcher.cancel()
        await asyncio.gather(self._dispatcher, return_exceptions=True)
        self._dispatcher = None

    async def drain(self, warning_after: float) -> None:
        """Wait, without a deadline, for claimed runs to finish storing results."""
        pending = set(self._tasks.values())
        if not pending:
            return
        _, pending = await asyncio.wait(pending, timeout=warning_after)
        if pending:
            logger.warning("Still storing %d review result(s); continuing to wait.", len(pending))
            await asyncio.wait(pending)

    # ── Dispatch ─────────────────────────────────────────────────────────────

    async def _dispatch_loop(self) -> None:
        while not is_shutting_down():
            self._wake.clear()
            try:
                await self.dispatch_once()
            except Exception:
                logger.exception("Review dispatch failed; retrying.")
            try:
                await asyncio.wait_for(self._wake.wait(), POLL_SEC)
            except asyncio.TimeoutError:
                pass

    async def dispatch_once(self) -> int:
        """Claim as many queued runs as there are free slots and start them."""
        free = max(1, settings.review_max_concurrent) - len(self._tasks)
        if free <= 0 or is_shutting_down():
            return 0
        # Not cancellable half-way: a committed claim always gets its task.
        claiming = asyncio.ensure_future(self._claim_and_spawn(free))
        try:
            return await asyncio.shield(claiming)
        except asyncio.CancelledError:
            await asyncio.gather(claiming, return_exceptions=True)
            raise

    async def _claim_and_spawn(self, limit: int) -> int:
        claimed = await self._claim(limit)
        for run_id in claimed:
            task = asyncio.create_task(self._execute(run_id), name=f"review-run:{run_id}")
            self._tasks[run_id] = task
            task.add_done_callback(lambda done, rid=run_id: self._finished(rid, done))
        return len(claimed)

    def _finished(self, run_id: uuid.UUID, task: asyncio.Task) -> None:
        self._tasks.pop(run_id, None)
        if not task.cancelled() and task.exception():
            logger.error("Review run %s crashed.", run_id, exc_info=task.exception())
        self.wake()

    async def _claim(self, limit: int) -> list[uuid.UUID]:
        async with get_engine().begin() as conn:
            candidates = (await conn.scalars(
                select(ReviewRun.id)
                .join(Submission, Submission.id == ReviewRun.submission_id)
                .where(ReviewRun.lifecycle_status == "queued",
                       Submission.ingestion_status == "succeeded")
                .order_by(ReviewRun.queued_at).limit(limit)
                .with_for_update(of=ReviewRun, skip_locked=True)
            )).all()
            claimed = []
            for run_id in candidates:
                if await conn.scalar(
                    insert(RunClaim)
                    .values(run_id=run_id, worker_id=self.worker_id,
                            expires_at=func.now() + LEASE_TTL)
                    .on_conflict_do_nothing(index_elements=["run_id"])
                    .returning(RunClaim.run_id)
                ) is None:
                    continue
                await conn.execute(
                    update(ReviewRun).where(ReviewRun.id == run_id)
                    .values(lifecycle_status="running", started_at=func.now(), last_error=None))
                claimed.append(run_id)
            return claimed

    # ── Execution ────────────────────────────────────────────────────────────

    async def _execute(self, run_id: uuid.UUID) -> None:
        async with get_engine().connect() as conn:
            locked = await conn.scalar(select(func.pg_try_advisory_lock(_advisory_key(run_id))))
            await conn.commit()
            if not locked:
                logger.warning("Run %s is locked by another worker; releasing it.", run_id)
                await self._requeue(conn, run_id)
                return
            try:
                await self._run(conn, run_id)
            finally:
                try:
                    await conn.rollback()
                    await conn.scalar(select(func.pg_advisory_unlock(_advisory_key(run_id))))
                    await conn.commit()
                except Exception:
                    # A connection in doubt must not return to the pool; closing
                    # it also releases the lock on the server.
                    logger.warning("Dropping the connection of run %s.", run_id)
                    await conn.invalidate()

    async def _run(self, conn: AsyncConnection, run_id: uuid.UUID) -> None:
        row = (await conn.execute(
            select(Submission.storage_object_key, Submission.original_filename,
                   Submission.overrides_json, ReviewRun.stage, ReviewRun.orchestrator_version)
            .join(ReviewRun, ReviewRun.submission_id == Submission.id)
            .where(ReviewRun.id == run_id)
        )).one()
        await conn.commit()

        stop = asyncio.Event()
        heartbeat = asyncio.create_task(self._heartbeat(conn, run_id, stop))
        result = error = None
        try:
            pdf_bytes = await asyncio.to_thread(storage.resolve(row.storage_object_key).read_bytes)
            result = await run_review(
                pdf_bytes, row.original_filename, ReviewStage(row.stage),
                ReviewOverrides(**(row.overrides_json or {})),
                architecture_only=row.orchestrator_version == ARCHITECTURE_VERSION,
            )
        except Exception as exc:
            error = exc
        finally:
            stop.set()
            await heartbeat

        if isinstance(error, (ReviewQueueFullError, ServiceShuttingDownError)):
            await self._requeue(conn, run_id)
        elif error is not None:
            await self._fail(conn, run_id, error)
        else:
            await self._store(conn, run_id, result)

    async def _store(self, conn: AsyncConnection, run_id: uuid.UUID, result) -> None:
        try:
            await asyncio.to_thread(pending_writes.write, run_id, result)
        except OSError:
            logger.exception("Could not spool run %s; writing to the database directly.", run_id)
        try:
            await persist_completion(conn, run_id, result, self.worker_id)
            await conn.commit()
        except Exception as exc:
            # The spool replays it, or drops it when the run is already final.
            level = logging.WARNING if isinstance(exc, OwnershipLost) else logging.ERROR
            logger.log(level, "Result of run %s kept in the spool: %r", run_id, exc)
            return
        pending_writes.remove(run_id)

    async def _heartbeat(
        self, conn: AsyncConnection, run_id: uuid.UUID, stop: asyncio.Event,
    ) -> None:
        """Extend the lease. Nothing else uses ``conn`` until this returns."""
        while True:
            try:
                await asyncio.wait_for(stop.wait(), HEARTBEAT_SEC)
                return
            except asyncio.TimeoutError:
                pass
            try:
                alive = await conn.scalar(
                    update(RunClaim)
                    .where(RunClaim.run_id == run_id, RunClaim.worker_id == self.worker_id)
                    .values(heartbeat_at=func.now(), expires_at=func.now() + LEASE_TTL)
                    .returning(RunClaim.run_id))
                await conn.commit()
            except Exception as exc:
                logger.warning("Heartbeat for run %s failed: %r", run_id, exc)
                return
            if alive is None:
                logger.warning("Lost the claim on run %s; its result will be spooled.", run_id)
                return

    async def _requeue(self, conn: AsyncConnection, run_id: uuid.UUID) -> None:
        released = await conn.scalar(
            delete(RunClaim)
            .where(RunClaim.run_id == run_id, RunClaim.worker_id == self.worker_id)
            .returning(RunClaim.run_id))
        if released is not None:
            await conn.execute(
                update(ReviewRun)
                .where(ReviewRun.id == run_id, ReviewRun.lifecycle_status == "running")
                .values(lifecycle_status="queued", started_at=None))
        await conn.commit()

    async def _fail(self, conn: AsyncConnection, run_id: uuid.UUID, exc: Exception) -> None:
        if isinstance(exc, DocumentIngestionError):
            error = f"{exc.error_code}: {exc.message}"
        elif isinstance(exc, FileNotFoundError):
            error = "stored_file_missing"
        else:
            logger.error("Review run %s failed.", run_id, exc_info=exc)
            error = f"internal_error: {type(exc).__name__}"
        try:
            await persist_failure(conn, run_id, error, self.worker_id)
            await conn.commit()
        except OwnershipLost:
            logger.warning("Run %s failed after its claim was lost.", run_id)
