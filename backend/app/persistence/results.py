"""Writing a finished review to the database (design §4.8a, §5, §6.7).

One short transaction covers the run row, the three agent results, the
findings, the claim release and the audit entry. The caller owns the
transaction and commits.
"""
from __future__ import annotations

import math
import uuid
from typing import Any

from sqlalchemy import delete, extract, func, null, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from app.db.models import (
    Agent1Result, Agent2AvResult, Agent2MaResult, AuditLog, Finding, ReviewRun, RunClaim, Submission,
)
from app.persistence.architecture_check import COMPONENT_BASIS, NOT_REQUESTED
from app.persistence.findings import derive_findings
from app.review.run_status import AgentRunStatus
from app.review.stages import is_agent2_applicable
from app.schemas.review import CombinedReviewResult

ORCHESTRATOR_VERSION = "phase2.v1"
RUN_SCHEMA_VERSION = "phase2.v1"
_WITH_PAYLOAD = {
    AgentRunStatus.COMPLETED, AgentRunStatus.PARTIAL, AgentRunStatus.NEEDS_MANUAL_VERIFICATION,
}


class OwnershipLost(Exception):
    """The run is no longer this writer's to complete."""


def json_safe(value: Any) -> Any:
    """PostgreSQL rejects NUL characters and NaN/Infinity, and extracted PDF
    text can contain the former."""
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {json_safe(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    return value


def _agent_row(run_id, stage, *, outcome, applicable, payload, column, version) -> dict:
    status, reason = outcome.status, outcome.reason
    if status in _WITH_PAYLOAD and payload is None:
        status, reason = AgentRunStatus.FAILED, reason or "The agent returned no result."
    if status in (AgentRunStatus.FAILED, AgentRunStatus.SKIPPED_MISSING_INPUTS):
        reason = reason or "No reason was reported."
    keeps_payload = status in _WITH_PAYLOAD
    return {
        "id": uuid.uuid4(), "run_id": run_id, "stage": stage, "status": status.value,
        "applicable": applicable, "reason": json_safe(reason),
        "warnings": json_safe(outcome.warnings),
        # JSON columns turn None into JSON 'null'; the CHECKs need SQL NULL.
        column: json_safe(payload.model_dump(mode="json")) if keeps_payload else null(),
        "payload_schema_version": version if keeps_payload else "none",
    }


async def _release_claim(conn: AsyncConnection, run_id: uuid.UUID, worker_id: str | None) -> None:
    """A worker must still hold its claim. ``worker_id=None`` is a recovery
    writer, which overrides whoever holds it."""
    release = delete(RunClaim).where(RunClaim.run_id == run_id)
    if worker_id is not None:
        release = release.where(RunClaim.worker_id == worker_id)
    released = await conn.scalar(release.returning(RunClaim.run_id))
    if worker_id is not None and released is None:
        raise OwnershipLost(str(run_id))


async def persist_completion(
    conn: AsyncConnection, run_id: uuid.UUID, result: CombinedReviewResult,
    worker_id: str | None,
) -> None:
    """Record a review that returned normally."""
    await _release_claim(conn, run_id, worker_id)
    open_states = ("running",) if worker_id is not None else ("queued", "running")
    started = func.coalesce(ReviewRun.started_at, ReviewRun.queued_at)
    row = (await conn.execute(
        update(ReviewRun)
        .where(ReviewRun.id == run_id, ReviewRun.lifecycle_status.in_(open_states))
        .values(
            lifecycle_status="completed",
            aggregate_status=result.review_aggregate_status.value,
            processing_warnings=json_safe(result.processing_warnings),
            started_at=started, completed_at=func.now(), last_error=None,
            duration_ms=func.round(extract("epoch", func.now() - started) * 1000),
        ).returning(ReviewRun.stage, ReviewRun.submission_id)
    )).one_or_none()
    if row is None:
        raise OwnershipLost(str(run_id))

    agent2 = is_agent2_applicable(result.stage)
    av, ma = result.agent2.av, result.agent2.ma
    rows = (
        (Agent1Result, _agent_row(
            run_id, row.stage, outcome=result.agent1, applicable=True,
            payload=result.agent1.result, column="payload_json", version="phase2.agent1.v1")),
        (Agent2AvResult, _agent_row(
            run_id, row.stage, outcome=av, applicable=agent2,
            payload=av.av_result, column="av_payload_json", version="phase2.agent2av.v1",
        ) | {"diagrams_detected": av.av_result.diagrams_detected if av.av_result else 0}),
        (Agent2MaResult, _agent_row(
            run_id, row.stage, outcome=ma, applicable=agent2,
            payload=ma.ma_result, column="ma_payload_json", version=(
                "phase2.agent2ma.components.v1" if ma.reason == COMPONENT_BASIS else "phase2.agent2ma.v1"))),
    )
    for model, values in rows:
        if model is Agent1Result and result.agent1.reason == NOT_REQUESTED:
            continue
        await conn.execute(
            insert(model).values(**values).on_conflict_do_nothing(index_elements=["run_id"]))

    drafts = derive_findings(result)
    if drafts:
        await conn.execute(insert(Finding).on_conflict_do_nothing(), [
            {"id": uuid.uuid4(), "run_id": run_id, "source": d.source, "severity": d.severity,
             "summary": json_safe(d.summary), "detail_json": json_safe(d.detail),
             "ref_fingerprint": d.fingerprint, "is_dismissed": False}
            for d in drafts
        ])
    await _audit(conn, "review_completed", run_id, row.submission_id, {
        "aggregate_status": result.review_aggregate_status.value, "findings": len(drafts),
        "sections": json_safe([s.model_dump(mode="json") for s in result.section_registry_summary]),
    })


async def persist_failure(
    conn: AsyncConnection, run_id: uuid.UUID, error: str, worker_id: str | None = None,
) -> None:
    """Record a review whose orchestration raised (lifecycle 'failed')."""
    await _release_claim(conn, run_id, worker_id)
    error = json_safe(error)[:500]
    submission_id = await conn.scalar(
        update(ReviewRun)
        .where(ReviewRun.id == run_id, ReviewRun.lifecycle_status.in_(("queued", "running")))
        .values(lifecycle_status="failed", aggregate_status="failed",
                completed_at=func.now(), last_error=error)
        .returning(ReviewRun.submission_id)
    )
    if submission_id is not None:
        await _audit(conn, "review_failed", run_id, submission_id, {"error": error})


async def _audit(conn, action, run_id, submission_id, details) -> None:
    project_id = await conn.scalar(
        select(Submission.project_id).where(Submission.id == submission_id))
    await conn.execute(insert(AuditLog).values(
        id=uuid.uuid4(), action=action, run_id=run_id, submission_id=submission_id,
        project_id=project_id, details_json=details,
    ))
