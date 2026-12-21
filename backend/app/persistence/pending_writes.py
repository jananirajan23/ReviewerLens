"""Crash-safe spool for finished reviews (design §6.4).

A result is written and fsynced here before its database transaction and
removed only after COMMIT, so an expensive review survives a database outage
or a crash in between.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import insert, select

from app.db.engine import get_engine
from app.db.models import AuditLog, ReviewRun
from app.persistence import storage
from app.persistence.results import OwnershipLost, persist_completion, persist_failure
from app.schemas.review import CombinedReviewResult

logger = logging.getLogger(__name__)

SCHEMA_VERSION = "phase2.spool.v1"
_BACKOFF_SEC = (5, 10, 20, 40, 80, 300)
_MAX_ATTEMPTS = 10

# run id -> (failed attempts, monotonic time of the next try)
_retries: dict[str, tuple[int, float]] = {}
_unknown_schema_logged: set[str] = set()


def _path(run_id: uuid.UUID) -> Path:
    return storage.resolve(f"{storage.PENDING}/{run_id}.json")


def write(run_id: uuid.UUID, result: CombinedReviewResult) -> None:
    body = result.model_dump_json()
    envelope = json.dumps({
        "schema_version": SCHEMA_VERSION, "run_id": str(run_id),
        "sha256": hashlib.sha256(body.encode()).hexdigest(), "body": body,
    })
    path = _path(run_id)
    tmp = path.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        handle.write(envelope)
        handle.flush()
        os.fsync(handle.fileno())
    storage.replace(tmp, path)


def remove(run_id: uuid.UUID) -> None:
    path = _path(run_id)
    path.unlink(missing_ok=True)
    storage.fsync_dir(path.parent)
    _retries.pop(str(run_id), None)


def _quarantine(path: Path) -> None:
    storage.replace(path, storage.resolve(f"{storage.QUARANTINE}/{path.name}"))


@contextmanager
def _exclusive(path: Path):
    """Yield False when another process is already replaying this file."""
    lock_path = path.with_suffix(".lock")
    with open(lock_path, "a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        yield True
    try:
        lock_path.unlink(missing_ok=True)
    except OSError:
        pass  # still open in another process


async def _audit(conn, action: str, run_id: uuid.UUID, **details) -> None:
    await conn.execute(insert(AuditLog).values(
        id=uuid.uuid4(), action=action, run_id=run_id, details_json=details))


async def replay_all(active: set[uuid.UUID]) -> int:
    """Replay every spooled result except those of runs this process is still
    writing itself. Returns the number completed."""
    done = 0
    for path in sorted(storage.resolve(storage.PENDING).glob("*.json")):
        try:
            run_id = uuid.UUID(path.stem)
        except ValueError:
            _quarantine(path)
            continue
        if run_id in active or time.monotonic() < _retries.get(path.stem, (0, 0.0))[1]:
            continue
        with _exclusive(path) as owned:
            if not owned:
                continue
            try:
                done += await _replay(path, run_id)
                _retries.pop(path.stem, None)
            except Exception as exc:
                await _record_failure(path, run_id, exc)
    return done


async def _replay(path: Path, run_id: uuid.UUID) -> bool:
    raw = await asyncio.to_thread(path.read_text, encoding="utf-8", errors="replace")
    engine = get_engine()
    async with engine.connect() as conn:
        lifecycle = await conn.scalar(
            select(ReviewRun.lifecycle_status).where(ReviewRun.id == run_id))
    if lifecycle is None:
        logger.warning("Spooled result for unknown run %s quarantined.", run_id)
        _quarantine(path)
        return False
    if lifecycle in ("completed", "failed"):
        remove(run_id)
        return False

    result = None
    try:
        envelope = json.loads(raw)
        version, body = envelope["schema_version"], envelope["body"]
        if hashlib.sha256(body.encode()).hexdigest() != envelope["sha256"]:
            raise ValueError("checksum mismatch")
        if version == SCHEMA_VERSION:
            result = CombinedReviewResult.model_validate_json(body)
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        logger.error("Spooled result for run %s is corrupt: %s", run_id, type(exc).__name__)
        async with engine.begin() as conn:
            await persist_failure(conn, run_id, "spool_corrupt")
            await _audit(conn, "spool_corrupt", run_id)
        _quarantine(path)
        return False
    if result is None:
        # Written by a newer version: keep it until a compatible reader runs.
        if path.stem not in _unknown_schema_logged:
            async with engine.begin() as conn:
                await _audit(conn, "spool_schema_unknown", run_id, version=str(version))
            _unknown_schema_logged.add(path.stem)
        return False

    try:
        async with engine.begin() as conn:
            await persist_completion(conn, run_id, result, worker_id=None)
    except OwnershipLost:
        remove(run_id)
        return False
    remove(run_id)
    logger.info("Replayed spooled result for run %s.", run_id)
    return True


async def _record_failure(path: Path, run_id: uuid.UUID, exc: Exception) -> None:
    attempts = _retries.get(path.stem, (0, 0.0))[0] + 1
    logger.warning("Replay of run %s failed (attempt %d): %r", run_id, attempts, exc)
    if attempts < _MAX_ATTEMPTS:
        delay = _BACKOFF_SEC[min(attempts, len(_BACKOFF_SEC)) - 1]
        _retries[path.stem] = (attempts, time.monotonic() + delay)
        return
    _quarantine(path)
    _retries.pop(path.stem, None)
    try:
        async with get_engine().begin() as conn:
            await _audit(conn, "pending_write_quarantined", run_id)
    except Exception:
        logger.exception("Could not audit the quarantine of run %s.", run_id)
