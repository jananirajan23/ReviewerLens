"""Failure handling and crash recovery of the review worker on PostgreSQL."""
from __future__ import annotations

import asyncio
import json
import uuid
from datetime import timedelta

import pytest
from sqlalchemy.exc import OperationalError

from app.persistence import pending_writes, reconciler, storage, worker as worker_module
from app.persistence.results import OwnershipLost, persist_completion
from app.review.concurrency import ReviewQueueFullError
from app.review.run_status import AgentRunStatus as S
from app.schemas.review import Agent1RunOutcome
from app.services.pdf_ingestion import DocumentIngestionError
from platform_tests.conftest import make_pdf, make_result


def _raise(exc):
    def handler(stage):
        raise exc
    return handler


def _worker(platform) -> worker_module.ReviewWorker:
    return platform.client.app.state.worker


def _stall(platform):
    """Submit a report whose review keeps running, as if its worker had died."""
    student, project = platform.project()
    platform.review.delay = 1.0
    run_id = platform.submit(student, project["id"], "R0")["run_id"]
    platform.wait(student, run_id, ("running",))
    return student, run_id


def test_orchestration_failure_can_be_retried(platform):
    student, project = platform.project()
    platform.review.handler = _raise(RuntimeError("secret internals"))
    run = platform.reviewed(student, project["id"], "R0")
    assert (run["lifecycle_status"], run["last_error"]) == ("failed", "internal_error: RuntimeError")
    assert run["can_retry"] and run["agent1"] is None
    platform.review.reset()
    student("POST", f"/review-runs/{run['id']}/retry")
    run = platform.wait(student, run["id"])
    assert run["lifecycle_status"] == "completed" and run["last_error"] is None and not run["can_retry"]
    assert student("POST", f"/review-runs/{run['id']}/retry", 409) == "NOT_RETRYABLE"


def _quota_failure(stage):
    return make_result(stage, agent1=Agent1RunOutcome(
        status=S.FAILED, reason="LLM error: LLM API call failed: Error code: 429 - {'error': 'rate limit in org_secret'}"))


def test_technical_failure_in_a_completed_run_can_be_retried(platform):
    student, project = platform.project()
    platform.review.handler = _quota_failure
    run = platform.reviewed(student, project["id"], "R0")
    assert (run["lifecycle_status"], run["aggregate_status"], run["can_retry"]) == ("completed", "failed", True)
    assert "usage limit" in run["agent1"]["reason"] and "org_secret" not in json.dumps(run)
    [(raw,)] = platform.sql("SELECT reason FROM agent1_result WHERE run_id = :id", id=run["id"])
    assert "org_secret" in raw  # kept for diagnosis
    platform.review.reset()
    queued = student("POST", f"/review-runs/{run['id']}/retry")
    assert queued["agent1"] is None and queued["findings_count"] == 0
    run = platform.wait(student, run["id"])
    assert (run["aggregate_status"], run["can_retry"]) == ("completed", False)
    [finding] = student("GET", f"/review-runs/{run['id']}/findings")
    assert finding["severity"] == "high"  # the old "could not run" finding is gone
    assert _next_stage_open(student, project)


def _next_stage_open(student, project):
    return student("GET", f"/projects/{project['id']}")["stages"][1]["unlocked"]


def test_retry_never_discards_faculty_work(platform):
    student, project = platform.project("Retry")
    faculty = platform.faculty("Retry")
    platform.review.handler = _quota_failure
    run = platform.reviewed(student, project["id"], "R0")
    [finding] = faculty("GET", f"/review-runs/{run['id']}/findings")
    faculty("POST", f"/findings/{finding['id']}/feedback", 201, json={"body": "Checked by hand."})
    assert not student("GET", f"/review-runs/{run['id']}")["can_retry"]
    assert student("POST", f"/review-runs/{run['id']}/retry", 409) == "NOT_RETRYABLE"


def test_unreadable_document_reports_the_reason(platform):
    student, project = platform.project()
    platform.review.handler = _raise(DocumentIngestionError("No text.", "NO_TEXT_EXTRACTED"))
    assert platform.reviewed(student, project["id"], "R0")["last_error"] == "NO_TEXT_EXTRACTED: No text."


def test_a_full_review_queue_requeues_instead_of_failing(platform):
    student, project = platform.project()
    outcomes = [ReviewQueueFullError("full")]

    def handler(stage):
        if outcomes:
            raise outcomes.pop()
        return make_result(stage)
    platform.review.handler = handler
    assert platform.reviewed(student, project["id"], "R0")["lifecycle_status"] == "completed"
    assert len(platform.review.calls) == 2


def test_result_survives_a_database_failure_at_completion(platform, monkeypatch):
    student, project = platform.project()

    async def broken(*args):
        raise OperationalError("UPDATE", {}, OSError("connection lost"))
    monkeypatch.setattr(worker_module, "persist_completion", broken)
    run_id = platform.submit(student, project["id"], "R0")["run_id"]
    spooled = storage.resolve(f"{storage.PENDING}/{run_id}.json")
    for _ in range(200):
        if spooled.exists() and not _worker(platform).active_runs:
            break
        platform.run(asyncio.sleep, 0.05)
    assert spooled.exists()
    assert student("GET", f"/review-runs/{run_id}")["lifecycle_status"] == "running"
    platform.run(reconciler.tick, _worker(platform))
    assert student("GET", f"/review-runs/{run_id}")["lifecycle_status"] == "completed"
    assert not spooled.exists() and len(platform.review.calls) == 1  # not reviewed twice


def test_corrupt_spool_file_is_quarantined(platform):
    student, run_id = _stall(platform)
    path = storage.resolve(f"{storage.PENDING}/{run_id}.json")
    path.write_text(json.dumps({"schema_version": pending_writes.SCHEMA_VERSION, "sha256": "0", "body": "{}"}))
    platform.run(pending_writes.replay_all, set())
    run = student("GET", f"/review-runs/{run_id}")
    assert (run["lifecycle_status"], run["last_error"]) == ("failed", "spool_corrupt")
    assert storage.resolve(f"{storage.QUARANTINE}/{run_id}.json").exists()


def test_dead_worker_run_returns_to_the_queue(platform):
    student, run_id = _stall(platform)
    platform.sql("UPDATE run_claims SET worker_id = 'dead', expires_at = now() - interval '20 seconds' "
                 "WHERE run_id = :id", id=run_id)
    assert platform.run(reconciler.sweep_leases) == 0  # still inside the grace margin
    platform.sql("UPDATE run_claims SET expires_at = now() - interval '2 minutes' WHERE run_id = :id", id=run_id)
    assert platform.run(reconciler.sweep_leases) == 1
    # The advisory lock keeps a second execution out until the first ends;
    # the run then completes exactly once.
    run = platform.wait(student, run_id)
    assert run["aggregate_status"] == "completed"
    assert platform.sql("SELECT count(*) FROM agent1_result WHERE run_id = :id", id=run_id) == [(1,)]


def test_heartbeat_extends_the_lease(platform, monkeypatch):
    monkeypatch.setattr(worker_module, "HEARTBEAT_SEC", 0.1)
    student, run_id = _stall(platform)
    query = "SELECT expires_at FROM run_claims WHERE run_id = :id"
    [(before,)] = platform.sql(query, id=run_id)
    platform.run(asyncio.sleep, 0.4)
    [(after,)] = platform.sql(query, id=run_id)
    assert after - before > timedelta(seconds=0.1)
    platform.wait(student, run_id)
    assert platform.sql(query, id=run_id) == []


def test_only_the_claim_owner_can_complete_a_run(platform):
    from app.db.engine import get_engine
    student, run_id = _stall(platform)

    async def complete():
        async with get_engine().begin() as conn:
            await persist_completion(conn, uuid.UUID(run_id), make_result("R0"), "someone-else")
    with pytest.raises(OwnershipLost):
        platform.run(complete)
    assert platform.wait(student, run_id)["aggregate_status"] == "completed"


def test_interrupted_uploads_are_finished(platform, monkeypatch):
    """A crash after the submission commits but before the file is moved."""
    from app.portal import reviews

    async def crash(_):
        raise ConnectionResetError
    monkeypatch.setattr(reviews, "finalise_submission", crash)
    student, project = platform.project()
    moved, lost = (platform.submit(student, project["id"], "R0") for _ in range(2))
    [(key,)] = platform.sql("SELECT staging_object_key FROM submissions WHERE id = :id", id=lost["submission_id"])
    storage.staging_path(key).unlink()
    platform.run(reconciler.recover_uploads)
    assert student("GET", f"/review-runs/{moved['run_id']}")["lifecycle_status"] == "queued"  # too recent to touch
    platform.sql("UPDATE submissions SET submitted_at = now() - interval '5 minutes' WHERE project_id = :id",
                 id=project["id"])
    platform.run(reconciler.recover_uploads)
    assert platform.wait(student, moved["run_id"])["aggregate_status"] == "completed"
    run = platform.wait(student, lost["run_id"])
    assert (run["lifecycle_status"], run["last_error"]) == ("failed", "submission_ingestion_failed")
    assert not run["can_retry"]


def test_file_checks(platform):
    student, project = platform.project()
    accepted = platform.submit(student, project["id"], "R0")
    platform.wait(student, accepted["run_id"])
    [(key,)] = platform.sql("SELECT storage_object_key FROM submissions WHERE id = :id", id=accepted["submission_id"])
    stray = storage.resolve(key).with_name(f"{uuid.uuid4()}.pdf")
    stray.write_bytes(make_pdf())
    storage.resolve(key).unlink()
    for _ in range(2):  # a missing file is reported once, not on every start
        platform.run(reconciler.check_files)
    assert not stray.exists() and list(storage.resolve(storage.ORPHANS).rglob(stray.name))
    assert platform.sql("SELECT count(*) FROM audit_log WHERE action = 'file_missing_for_submission' "
                        "AND submission_id = :id", id=accepted["submission_id"]) == [(1,)]


@pytest.mark.parametrize("key", ["../outside.pdf", "2026/../../x.pdf", "", "C:/Windows/x.pdf", "/etc/passwd"])
def test_storage_keys_cannot_escape_the_root(platform, key):
    with pytest.raises(ValueError):
        storage.resolve(key)
