"""Recovery after crashes: leases, interrupted uploads, file/DB drift (design §6.5–6.6)."""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from datetime import timedelta

from sqlalchemy import delete, exists, func, insert, select, update

from app.db.engine import get_engine
from app.db.models import AuditLog, ReviewRun, RunClaim, Submission
from app.persistence import pending_writes, storage
from app.persistence.results import persist_failure
from app.persistence.worker import ReviewWorker

logger = logging.getLogger(__name__)

TICK_SEC = 30.0
LEASE_GRACE = timedelta(seconds=30)
STAGING_GRACE_SEC = 3600
# A younger pending upload is probably still being handled by its request.
UPLOAD_SETTLE = timedelta(minutes=2)


async def sweep_leases() -> int:
    """Return the runs of dead workers to the queue."""
    async with get_engine().begin() as conn:
        await conn.execute(delete(RunClaim).where(RunClaim.expires_at < func.now() - LEASE_GRACE))
        orphans = (await conn.scalars(
            update(ReviewRun)
            .where(ReviewRun.lifecycle_status == "running",
                   ~exists().where(RunClaim.run_id == ReviewRun.id))
            .values(lifecycle_status="queued", started_at=None)
            .returning(ReviewRun.id)
        )).all()
        for run_id in orphans:
            await conn.execute(insert(AuditLog).values(
                id=uuid.uuid4(), action="review_requeued", run_id=run_id,
                details_json={"reason": "worker_lost"}))
    return len(orphans)


async def finalise_submission(submission_id: uuid.UUID) -> bool:
    """Move a staged upload to final storage and settle its status.

    Runs right after the submission commits and again from the reconciler, so
    it must succeed from any crash point in between.
    """
    engine = get_engine()
    async with engine.connect() as conn:
        row = (await conn.execute(
            select(Submission.staging_object_key, Submission.storage_object_key,
                   Submission.file_sha256, ReviewRun.id.label("run_id"))
            .join(ReviewRun, ReviewRun.submission_id == Submission.id)
            .where(Submission.id == submission_id, Submission.ingestion_status == "pending")
        )).one_or_none()
    if row is None:
        return False

    def move() -> None:
        if row.staging_object_key and storage.staging_path(row.staging_object_key).exists():
            storage.finalise(row.staging_object_key, row.storage_object_key)
        if storage.file_sha256(storage.resolve(row.storage_object_key)) != row.file_sha256:
            raise OSError("stored file does not match its checksum")

    pending = (Submission.id == submission_id, Submission.ingestion_status == "pending")
    try:
        await asyncio.to_thread(move)
    except OSError as exc:
        logger.error("Could not store submission %s: %r", submission_id, exc)
        async with engine.begin() as conn:
            await conn.execute(update(Submission).where(*pending).values(
                ingestion_status="failed",
                ingestion_errors={"reason": "file_not_stored", "type": type(exc).__name__}))
            await persist_failure(conn, row.run_id, "submission_ingestion_failed")
        return False
    async with engine.begin() as conn:
        await conn.execute(update(Submission).where(*pending).values(
            ingestion_status="succeeded", staging_object_key=None))
    return True


async def recover_uploads() -> None:
    async with get_engine().connect() as conn:
        stuck = (await conn.scalars(
            select(Submission.id).where(
                Submission.ingestion_status == "pending",
                Submission.submitted_at < func.now() - UPLOAD_SETTLE)
        )).all()
        in_use = set((await conn.scalars(
            select(Submission.staging_object_key).where(Submission.staging_object_key.is_not(None))
        )).all())
    for submission_id in stuck:
        await finalise_submission(submission_id)
    cutoff = time.time() - STAGING_GRACE_SEC
    for path in storage.resolve(storage.STAGING).glob("*.pdf"):
        if path.stem not in in_use and path.stat().st_mtime < cutoff:
            path.unlink(missing_ok=True)


async def check_files() -> None:
    """Startup check: report missing files and quarantine files nobody owns."""
    async with get_engine().connect() as conn:
        rows = (await conn.execute(
            select(Submission.id, Submission.project_id, Submission.storage_object_key,
                   Submission.ingestion_status))).all()
        reported = set((await conn.scalars(
            select(AuditLog.submission_id).where(AuditLog.action == "file_missing_for_submission")
        )).all())
    for row in rows:
        if (row.ingestion_status == "succeeded" and row.id not in reported
                and not storage.resolve(row.storage_object_key).exists()):
            logger.error("Stored report missing for submission %s.", row.id)
            async with get_engine().begin() as conn:
                await conn.execute(insert(AuditLog).values(
                    id=uuid.uuid4(), action="file_missing_for_submission",
                    submission_id=row.id, project_id=row.project_id, details_json={}))
    base = storage.root()
    known = {row.storage_object_key for row in rows}
    for path in base.glob("[0-9][0-9][0-9][0-9]/[0-9][0-9]/*.pdf"):
        key = path.relative_to(base).as_posix()
        if key not in known:
            target = storage.resolve(f"{storage.ORPHANS}/{key}")
            target.parent.mkdir(parents=True, exist_ok=True)
            storage.replace(path, target)
            logger.warning("Moved a report file without a submission to quarantine: %s", key)


async def tick(worker: ReviewWorker) -> None:
    # Spooled results first, so a finished review is stored rather than re-run.
    await pending_writes.replay_all(worker.active_runs)
    await sweep_leases()
    await recover_uploads()
    worker.wake()


async def loop(worker: ReviewWorker) -> None:
    while True:
        await asyncio.sleep(TICK_SEC)
        try:
            await tick(worker)
        except Exception:
            logger.exception("Reconciliation failed; retrying on the next tick.")
