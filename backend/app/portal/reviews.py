"""Submissions, review runs, findings, faculty feedback and corrective actions."""
from __future__ import annotations

import asyncio
import logging
import re
import uuid
from collections import defaultdict
from datetime import datetime
from typing import Annotated, Any, Literal, Optional

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, StringConstraints
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.auth.policies import (
    BLOCKING_STATUSES, CLOSED_PROJECT_STATUSES, STAGES, allowed_transitions, load_stage_facts,
    stage_locked_reason, visible_projects,
)
from app.core.config import settings
from app.db.models import (
    Agent1Result, Agent2AvResult, Agent2MaResult, CorrectiveAction, FacultyFeedback, Finding,
    Project, ReviewRun, Submission, TeamMember, User,
)
from app.persistence import storage
from app.persistence.architecture_check import VERSION as ARCHITECTURE_VERSION
from app.persistence.reconciler import finalise_submission
from app.persistence.results import ORCHESTRATOR_VERSION, RUN_SCHEMA_VERSION, json_safe
from app.portal.common import CurrentUser, Reviewer, Session, Student, api_error, audit, visible_project
from app.portal.messages import public_payload, public_text
from app.portal.scores import Score, architecture_score, literature_score
from app.portal.projects import Stage, sync_review_status
from app.review.concurrency import is_shutting_down

logger = logging.getLogger(__name__)
router = APIRouter(tags=["review workflow"])

Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4096)]
Kind = Literal["literature", "architecture", "full"]
ActionStatus = Literal["open", "in_progress", "submitted", "resolved", "rejected"]
# Finding categories that mean "the tool failed" (which includes a diagram it
# could not read), not "the report has a problem".
_TECHNICAL = {"evaluation_failed", "objectives_not_assessed", "topics_not_assessed",
              "research_gap_not_assessed", "diagrams_not_read", "verification_incomplete",
              "diagram_insufficient_evidence"}
_SEVERITY_ORDER = ("critical", "high", "medium", "low", "info")


# ── Schemas ──────────────────────────────────────────────────────────────────


class SubmissionAccepted(BaseModel):
    submission_id: uuid.UUID
    run_id: uuid.UUID
    poll_url: str


class SubmissionOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    stage: Stage
    attempt_no: int
    original_filename: str
    file_size_bytes: int
    submitted_at: datetime
    submitted_by_name: str
    ingestion_status: str
    run_id: uuid.UUID
    lifecycle_status: str
    aggregate_status: Optional[str]
    findings_count: int
    kind: Kind
    score: Optional[int]


class ProjectFeedbackOut(BaseModel):
    id: uuid.UUID
    author_name: str
    body: str
    created_at: datetime
    run_id: uuid.UUID
    kind: Kind
    original_filename: str
    finding_summary: Optional[str]


class AgentResultOut(BaseModel):
    status: str
    applicable: bool
    reason: Optional[str]
    warnings: list[str]
    payload_schema_version: str
    payload: Optional[dict[str, Any]]


class AvResultOut(AgentResultOut):
    diagrams_detected: int


class RunOut(BaseModel):
    id: uuid.UUID
    submission_id: uuid.UUID
    project_id: uuid.UUID
    project_title: str
    stage: Stage
    attempt_no: int
    original_filename: str
    lifecycle_status: str
    aggregate_status: Optional[str]
    processing_warnings: list[str]
    queued_at: datetime
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    duration_ms: Optional[int]
    last_error: Optional[str]
    can_retry: bool
    agent1: Optional[AgentResultOut]
    agent2_av: Optional[AvResultOut]
    agent2_ma: Optional[AgentResultOut]
    findings_count: int
    kind: Kind
    score: Optional[Score]


class FeedbackIn(BaseModel):
    body: Body


class FeedbackOut(BaseModel):
    id: uuid.UUID
    run_id: Optional[uuid.UUID]
    finding_id: Optional[uuid.UUID]
    author_name: str
    author_id: uuid.UUID
    body: str
    created_at: datetime


class ActionIn(BaseModel):
    instruction: Body
    assigned_to: uuid.UUID
    due_at: Optional[datetime] = None


class ActionPatchIn(BaseModel):
    status: ActionStatus
    resolution_submission_id: Optional[uuid.UUID] = None


class ActionOut(BaseModel):
    id: uuid.UUID
    finding_id: uuid.UUID
    finding_summary: str
    finding_severity: str
    finding_source: str
    run_id: uuid.UUID
    stage: Stage
    instruction: Optional[str]
    assigned_to: uuid.UUID
    assigned_to_name: str
    status: ActionStatus
    resolution_submission_id: Optional[uuid.UUID]
    due_at: Optional[datetime]
    closed_at: Optional[datetime]
    created_at: datetime
    allowed_transitions: list[ActionStatus]


class FindingOut(BaseModel):
    id: uuid.UUID
    run_id: uuid.UUID
    source: str
    severity: str
    summary: str
    detail: dict[str, Any]
    is_dismissed: bool
    created_at: datetime
    feedback: list[FeedbackOut]
    corrective_actions: list[ActionOut]


class FindingPatchIn(BaseModel):
    is_dismissed: bool


# ── Submissions ──────────────────────────────────────────────────────────────


def _clean_filename(name: str | None) -> str:
    base = re.split(r"[\\/]", name or "")[-1]
    base = re.sub(r"[\x00-\x1f\x7f]", "", base).strip()
    return base[-200:] or "report.pdf"


def _check_stage(facts, project: Project, stage: str) -> None:
    if reason := stage_locked_reason(facts, project.status, stage):
        raise api_error(409, "STAGE_NOT_UNLOCKED", reason)


@router.post("/submissions", response_model=SubmissionAccepted, status_code=202)
async def submit(
    request: Request, user: Student, session: Session,
    project_id: Annotated[uuid.UUID, Form()], stage: Annotated[Stage, Form()],
    file: Annotated[UploadFile, File()],
    project_title: Annotated[Optional[str], Form(max_length=1000)] = None,
    problem_statement: Annotated[Optional[str], Form(max_length=20000)] = None,
    objectives: Annotated[Optional[str], Form(max_length=20000)] = None,
    proposed_approach: Annotated[Optional[str], Form(max_length=20000)] = None,
    claimed_research_gap: Annotated[Optional[str], Form(max_length=20000)] = None,
):
    """Store a report for a stage and queue its full review (design §6.1)."""
    overrides = {key: json_safe(value.strip()) for key, value in {
        "project_title": project_title, "problem_statement": problem_statement,
        "objectives": objectives, "proposed_approach": proposed_approach,
        "claimed_research_gap": claimed_research_gap,
    }.items() if value and value.strip()}
    return await _accept(request, user, session, project_id, stage, file, overrides)


# Each kind of check keeps its uploads under the stage that runs its agents.
_CHECK_STAGE = {"literature": "R0", "architecture": "R1"}


@router.post("/projects/{project_id}/checks", response_model=SubmissionAccepted, status_code=202)
async def check_report(
    project_id: uuid.UUID, request: Request, user: Student, session: Session,
    kind: Annotated[Literal["literature", "architecture"], Form()],
    file: Annotated[UploadFile, File()],
):
    """Check one aspect of a report. Unlike stage submissions this can be done
    at any time, and uploading the same file again returns its earlier result."""
    return await _accept(request, user, session, project_id, _CHECK_STAGE[kind], file, {}, kind=kind)


async def _accept(
    request: Request, user: User, session: AsyncSession, project_id: uuid.UUID, stage: str,
    file: UploadFile, overrides: dict, *, kind: str | None = None,
) -> SubmissionAccepted:
    async def check_allowed(project: Project) -> None:
        if kind is None:
            _check_stage(await load_stage_facts(session, project_id), project, stage)
        elif project.status in CLOSED_PROJECT_STATUSES:
            raise api_error(409, "PROJECT_CLOSED", f"The project is {project.status}.")

    if is_shutting_down():
        raise api_error(503, "SERVICE_SHUTTING_DOWN", "The service is restarting. Try again shortly.")
    user_id = user.id
    # Fast pre-check; the authoritative one runs under the project lock below.
    await check_allowed(await visible_project(session, user, project_id))
    await session.commit()  # no connection is held while the file is written

    filename = _clean_filename(file.filename)
    if not filename.lower().endswith(".pdf"):
        raise api_error(400, "INVALID_EXTENSION", "Only PDF files are accepted.")
    try:
        staged = await asyncio.to_thread(
            storage.stage_upload, file.file, settings.max_upload_size_bytes)
    except storage.UploadRejected as exc:
        raise api_error(exc.status, exc.error_code, exc.detail) from exc

    committed = False
    try:
        # Lock order everywhere: project row, then the (project, stage) lock.
        project = await visible_project(session, user, project_id, lock=True)
        await check_allowed(project)
        await session.execute(select(func.pg_advisory_xact_lock(
            func.hashtextextended(f"{project_id}:{stage}", 0))))
        same_stage = (Submission.project_id == project_id, Submission.stage == stage)
        earlier = (await session.execute(
            select(Submission.id, ReviewRun.id).join(ReviewRun, ReviewRun.submission_id == Submission.id)
            .where(*same_stage, Submission.file_sha256 == staged.sha256))).one_or_none()
        if earlier and kind:
            return _accepted(*earlier)
        if earlier:
            raise api_error(409, "DUPLICATE_SUBMISSION", "This exact file was already submitted for this stage.")
        attempt = 1 + await session.scalar(
            select(func.coalesce(func.max(Submission.attempt_no), 0)).where(*same_stage))
        submission_id, run_id = uuid.uuid4(), uuid.uuid4()
        submission = Submission(
            id=submission_id, project_id=project_id, stage=stage, attempt_no=attempt,
            submitted_by=user_id, storage_object_key=storage.object_key(submission_id),
            staging_object_key=staged.key, file_sha256=staged.sha256,
            file_size_bytes=staged.size, original_filename=filename,
            mime_type="application/pdf", ingestion_status="pending")
        if overrides:
            submission.overrides_json = overrides
        session.add(submission)
        await session.flush()
        session.add(ReviewRun(
            id=run_id, submission_id=submission_id, stage=stage, lifecycle_status="queued",
            orchestrator_version=ARCHITECTURE_VERSION if kind == "architecture" else ORCHESTRATOR_VERSION,
            request_id=str(uuid.uuid4()),
            payload_schema_version=RUN_SCHEMA_VERSION))
        await session.flush()
        if project.status == "draft":
            project.status = "in_review"
        if kind is None and STAGES.index(stage) > STAGES.index(project.current_stage):
            project.current_stage = stage
        project.updated_at = func.now()
        ids = dict(actor=user, project_id=project_id, submission_id=submission_id, run_id=run_id)
        audit(session, "submission_created", **ids,
              details={"stage": stage, "attempt_no": attempt, "filename": filename})
        audit(session, "run_enqueue_requested", **ids)
        await session.commit()
        committed = True
    except IntegrityError as exc:
        raise api_error(409, "DUPLICATE_SUBMISSION", "This submission conflicts with another one. Try again.") from exc
    finally:
        if not committed:
            await asyncio.to_thread(storage.discard_staged, staged.key)

    # From here the reconciler can finish the job, so errors do not undo it.
    try:
        await finalise_submission(submission_id)
    except Exception:
        logger.exception("Submission %s will be finalised by the reconciler.", submission_id)
    if worker := getattr(request.app.state, "worker", None):
        worker.wake()
    return _accepted(submission_id, run_id)


def _accepted(submission_id: uuid.UUID, run_id: uuid.UUID) -> SubmissionAccepted:
    return SubmissionAccepted(
        submission_id=submission_id, run_id=run_id, poll_url=f"/api/review-runs/{run_id}")


def _kind(run: ReviewRun) -> str:
    if run.orchestrator_version == ARCHITECTURE_VERSION:
        return "architecture"
    return "literature" if run.stage == "R0" else "full"


def _score(run: ReviewRun, a1: dict | None, av: dict | None, ma: dict | None, ma_reason: str | None) -> Score | None:
    if run.lifecycle_status != "completed":
        return None
    if _kind(run) == "architecture":
        return architecture_score(av, ma, ma_reason)
    return literature_score(a1) if _kind(run) == "literature" else None


def _findings_count():
    return (select(func.count()).select_from(Finding)
            .where(Finding.run_id == ReviewRun.id, Finding.is_dismissed.is_(False))
            .correlate(ReviewRun).scalar_subquery())


@router.get("/projects/{project_id}/submissions", response_model=list[SubmissionOut])
async def list_submissions(project_id: uuid.UUID, user: CurrentUser, session: Session):
    await visible_project(session, user, project_id)
    rows = await session.execute(
        select(Submission, ReviewRun, User.display_name, _findings_count(), Agent1Result.payload_json,
               Agent2AvResult.av_payload_json, Agent2MaResult.ma_payload_json, Agent2MaResult.reason)
        .join(ReviewRun, ReviewRun.submission_id == Submission.id)
        .outerjoin(Agent1Result, Agent1Result.run_id == ReviewRun.id)
        .outerjoin(Agent2AvResult, Agent2AvResult.run_id == ReviewRun.id)
        .outerjoin(Agent2MaResult, Agent2MaResult.run_id == ReviewRun.id)
        .join(User, User.id == Submission.submitted_by)
        .where(Submission.project_id == project_id).order_by(Submission.submitted_at.desc()))
    return [SubmissionOut(
        id=s.id, project_id=s.project_id, stage=s.stage, attempt_no=s.attempt_no,
        original_filename=s.original_filename, file_size_bytes=s.file_size_bytes,
        submitted_at=s.submitted_at, submitted_by_name=name, ingestion_status=s.ingestion_status,
        run_id=r.id, lifecycle_status=r.lifecycle_status, aggregate_status=r.aggregate_status,
        findings_count=count, kind=_kind(r), score=score.overall if (score := _score(r, *results)) else None,
    ) for s, r, name, count, *results in rows]


@router.get("/projects/{project_id}/feedback", response_model=list[ProjectFeedbackOut])
async def list_project_feedback(project_id: uuid.UUID, user: CurrentUser, session: Session):
    """Everything faculty wrote about the project's reviews, newest first."""
    await visible_project(session, user, project_id)
    rows = await session.execute(
        select(FacultyFeedback, User.display_name, ReviewRun, Submission.original_filename, Finding.summary)
        .outerjoin(Finding, Finding.id == FacultyFeedback.finding_id)
        .join(ReviewRun, ReviewRun.id == func.coalesce(FacultyFeedback.run_id, Finding.run_id))
        .join(Submission, Submission.id == ReviewRun.submission_id)
        .join(User, User.id == FacultyFeedback.author_id)
        .where(Submission.project_id == project_id).order_by(FacultyFeedback.created_at.desc()))
    return [ProjectFeedbackOut(
        id=f.id, author_name=name, body=f.body, created_at=f.created_at, run_id=run.id, kind=_kind(run),
        original_filename=filename, finding_summary=summary) for f, name, run, filename, summary in rows]


@router.get("/submissions/{submission_id}/file")
async def download(submission_id: uuid.UUID, user: CurrentUser, session: Session):
    submission = await session.scalar(
        select(Submission).join(Project, Project.id == Submission.project_id)
        .where(Submission.id == submission_id, visible_projects(user)))
    path = storage.resolve(submission.storage_object_key) if submission else None
    if path is None or not path.is_file():
        raise api_error(404, "FILE_NOT_FOUND", "The report file is not available.")
    return FileResponse(path, media_type="application/pdf", filename=submission.original_filename,
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


# ── Review runs ──────────────────────────────────────────────────────────────


async def _visible_run(
    session: AsyncSession, user: User, run_id: uuid.UUID, *, lock: bool = False,
) -> tuple[ReviewRun, Submission, Project]:
    row = (await session.execute(
        select(ReviewRun, Submission, Project)
        .join(Submission, Submission.id == ReviewRun.submission_id)
        .join(Project, Project.id == Submission.project_id)
        .where(ReviewRun.id == run_id, visible_projects(user)))).one_or_none()
    if row is None:
        raise api_error(404, "RUN_NOT_FOUND", "Review not found.")
    run, submission, project = row
    if lock:
        project = await visible_project(session, user, project.id, lock=True)
        await session.refresh(run)
    return run, submission, project


def _agent_out(row, payload: dict | None, cls=AgentResultOut, **extra):
    if row is None:
        return None
    return cls(status=row.status, applicable=row.applicable, reason=public_text(row.reason),
               warnings=[public_text(w) for w in row.warnings or []],
               payload_schema_version=row.payload_schema_version,
               payload=public_payload(payload), **extra)


async def _can_retry(session: AsyncSession, run: ReviewRun, submission: Submission, project: Project) -> bool:
    """A review can run again when it failed, or when it completed but some
    check did not work for a technical reason (LLM quota, no OCR). Without
    this the student would be stuck, as the same PDF cannot be submitted
    twice. Findings that faculty have already acted on are never replaced."""
    if submission.ingestion_status != "succeeded" or project.status in CLOSED_PROJECT_STATUSES:
        return False
    if run.lifecycle_status != "completed":
        return run.lifecycle_status == "failed"
    findings = (await session.execute(select(
        Finding.detail_json["category"].as_string(), Finding.is_dismissed,
        select(FacultyFeedback.id).where(FacultyFeedback.finding_id == Finding.id).exists(),
        select(CorrectiveAction.id).where(CorrectiveAction.finding_id == Finding.id).exists(),
    ).where(Finding.run_id == run.id))).all()
    return (any(category in _TECHNICAL for category, *_ in findings)
            and not any(any(acted_on) for _, *acted_on in findings))


async def _run_out(session, run: ReviewRun, submission: Submission, project: Project) -> RunOut:
    a1 = await session.scalar(select(Agent1Result).where(Agent1Result.run_id == run.id))
    av = await session.scalar(select(Agent2AvResult).where(Agent2AvResult.run_id == run.id))
    ma = await session.scalar(select(Agent2MaResult).where(Agent2MaResult.run_id == run.id))
    count = await session.scalar(select(func.count()).select_from(Finding).where(
        Finding.run_id == run.id, Finding.is_dismissed.is_(False)))
    return RunOut(
        id=run.id, submission_id=submission.id, project_id=project.id, project_title=project.title,
        stage=run.stage, attempt_no=submission.attempt_no,
        original_filename=submission.original_filename, lifecycle_status=run.lifecycle_status,
        aggregate_status=run.aggregate_status, processing_warnings=[public_text(w) for w in run.processing_warnings or []],
        queued_at=run.queued_at, started_at=run.started_at, completed_at=run.completed_at,
        duration_ms=run.duration_ms, last_error=public_text(run.last_error),
        can_retry=await _can_retry(session, run, submission, project),
        agent1=_agent_out(a1, a1 and a1.payload_json),
        agent2_av=_agent_out(av, av and av.av_payload_json, AvResultOut,
                             diagrams_detected=av.diagrams_detected if av else 0),
        agent2_ma=_agent_out(ma, ma and ma.ma_payload_json), findings_count=count, kind=_kind(run),
        score=_score(run, a1 and a1.payload_json, av and av.av_payload_json, ma and ma.ma_payload_json, ma and ma.reason))


@router.get("/review-runs/{run_id}", response_model=RunOut)
async def get_run(run_id: uuid.UUID, user: CurrentUser, session: Session):
    return await _run_out(session, *await _visible_run(session, user, run_id))


@router.post("/review-runs/{run_id}/retry", response_model=RunOut)
async def retry_run(run_id: uuid.UUID, user: CurrentUser, request: Request, session: Session):
    """Queue a run again after a technical failure, replacing its results."""
    run, submission, project = await _visible_run(session, user, run_id, lock=True)
    if not await _can_retry(session, run, submission, project):
        raise api_error(409, "NOT_RETRYABLE", "This review cannot be run again.")
    audit(session, "review_retried", actor=user, project_id=project.id,
          submission_id=submission.id, run_id=run.id, details={
              "previous_error": run.last_error, "previous_aggregate_status": run.aggregate_status})
    for model in (Finding, Agent1Result, Agent2AvResult, Agent2MaResult):
        await session.execute(delete(model).where(model.run_id == run.id))
    run.lifecycle_status, run.aggregate_status, run.last_error = "queued", None, None
    run.queued_at = func.now()
    run.started_at = run.completed_at = run.duration_ms = None
    await session.commit()
    await session.refresh(run)
    if worker := getattr(request.app.state, "worker", None):
        worker.wake()
    return await _run_out(session, run, submission, project)


# ── Findings, feedback, corrective actions ───────────────────────────────────


def _feedback_out(feedback: FacultyFeedback, author_name: str) -> FeedbackOut:
    return FeedbackOut(id=feedback.id, run_id=feedback.run_id, finding_id=feedback.finding_id,
                       author_name=author_name, author_id=feedback.author_id,
                       body=feedback.body, created_at=feedback.created_at)


async def _feedback(session: AsyncSession, *conditions) -> list[FeedbackOut]:
    rows = await session.execute(
        select(FacultyFeedback, User.display_name).join(User, User.id == FacultyFeedback.author_id)
        .where(*conditions).order_by(FacultyFeedback.created_at))
    return [_feedback_out(*row) for row in rows]


async def _actions(session: AsyncSession, user: User, *conditions) -> list[ActionOut]:
    assignee = aliased(User)
    rows = await session.execute(
        select(CorrectiveAction, Finding, ReviewRun.stage, Project.status,
               assignee.display_name, FacultyFeedback.body)
        .join(Finding, Finding.id == CorrectiveAction.finding_id)
        .join(ReviewRun, ReviewRun.id == Finding.run_id)
        .join(Submission, Submission.id == ReviewRun.submission_id)
        .join(Project, Project.id == Submission.project_id)
        .join(assignee, assignee.id == CorrectiveAction.assigned_to)
        .outerjoin(FacultyFeedback, FacultyFeedback.id == CorrectiveAction.feedback_id)
        .where(*conditions).order_by(CorrectiveAction.created_at.desc()))
    return [ActionOut(
        id=a.id, finding_id=f.id, finding_summary=f.summary, finding_severity=f.severity,
        finding_source=f.source, run_id=f.run_id, stage=stage, instruction=body,
        assigned_to=a.assigned_to, assigned_to_name=name, status=a.status,
        resolution_submission_id=a.resolution_submission_id, due_at=a.due_at,
        closed_at=a.closed_at, created_at=a.created_at,
        allowed_transitions=([] if project_status in CLOSED_PROJECT_STATUSES
                             else allowed_transitions(user.role, a.status)),
    ) for a, f, stage, project_status, name, body in rows]


async def _findings_out(session, user: User, findings: list[Finding]) -> list[FindingOut]:
    ids = [f.id for f in findings]
    feedback, actions = defaultdict(list), defaultdict(list)
    for item in await _feedback(session, FacultyFeedback.finding_id.in_(ids)):
        feedback[item.finding_id].append(item)
    for item in await _actions(session, user, CorrectiveAction.finding_id.in_(ids)):
        actions[item.finding_id].append(item)
    return [FindingOut(
        id=f.id, run_id=f.run_id, source=f.source, severity=f.severity, summary=f.summary,
        detail=public_payload(f.detail_json), is_dismissed=f.is_dismissed, created_at=f.created_at,
        feedback=feedback[f.id], corrective_actions=actions[f.id],
    ) for f in findings]


@router.get("/review-runs/{run_id}/findings", response_model=list[FindingOut])
async def list_findings(run_id: uuid.UUID, user: CurrentUser, session: Session):
    await _visible_run(session, user, run_id)
    findings = list(await session.scalars(select(Finding).where(Finding.run_id == run_id)))
    findings.sort(key=lambda f: (_SEVERITY_ORDER.index(f.severity), f.source, f.summary))
    return await _findings_out(session, user, findings)


async def _visible_finding(session, user: User, finding_id: uuid.UUID, *, lock: bool = False):
    finding = await session.get(Finding, finding_id)
    if finding is None:
        raise api_error(404, "FINDING_NOT_FOUND", "Finding not found.")
    run, submission, project = await _visible_run(session, user, finding.run_id, lock=lock)
    if lock:
        await session.refresh(finding)
    return finding, run, submission, project


@router.patch("/findings/{finding_id}", response_model=FindingOut)
async def update_finding(finding_id: uuid.UUID, data: FindingPatchIn, user: Reviewer, session: Session):
    finding, run, submission, project = await _visible_finding(session, user, finding_id, lock=True)
    if data.is_dismissed and await session.scalar(select(CorrectiveAction.id).where(
            CorrectiveAction.finding_id == finding.id,
            CorrectiveAction.status.in_(BLOCKING_STATUSES)).limit(1)):
        raise api_error(409, "FINDING_HAS_ACTIONS", "Close this finding's corrective actions first.")
    if finding.is_dismissed != data.is_dismissed:
        finding.is_dismissed = data.is_dismissed
        audit(session, "finding_dismissed" if data.is_dismissed else "finding_restored",
              actor=user, project_id=project.id, submission_id=submission.id, run_id=run.id,
              target=("finding", finding.id), details={"summary": finding.summary})
    await session.commit()
    return (await _findings_out(session, user, [finding]))[0]


@router.get("/review-runs/{run_id}/feedback", response_model=list[FeedbackOut])
async def list_run_feedback(run_id: uuid.UUID, user: CurrentUser, session: Session):
    await _visible_run(session, user, run_id)
    return await _feedback(session, FacultyFeedback.run_id == run_id)


async def _add_feedback(session, user, body, run, submission, project, finding=None) -> FacultyFeedback:
    feedback = FacultyFeedback(
        id=uuid.uuid4(), author_id=user.id, body=json_safe(body),
        run_id=None if finding else run.id, finding_id=finding.id if finding else None)
    session.add(feedback)
    await session.flush()
    audit(session, "feedback_added", actor=user, project_id=project.id, submission_id=submission.id,
          run_id=run.id, target=("faculty_feedback", feedback.id),
          details={"finding_summary": finding.summary} if finding else {})
    return feedback


@router.post("/review-runs/{run_id}/feedback", response_model=FeedbackOut, status_code=201)
async def add_run_feedback(run_id: uuid.UUID, data: FeedbackIn, user: Reviewer, session: Session):
    row = await _visible_run(session, user, run_id)
    feedback = await _add_feedback(session, user, data.body, *row)
    await session.commit()
    return _feedback_out(feedback, user.display_name)


@router.post("/findings/{finding_id}/feedback", response_model=FeedbackOut, status_code=201)
async def add_finding_feedback(finding_id: uuid.UUID, data: FeedbackIn, user: Reviewer, session: Session):
    finding, *row = await _visible_finding(session, user, finding_id, lock=True)
    feedback = await _add_feedback(session, user, data.body, *row, finding)
    await session.commit()
    return _feedback_out(feedback, user.display_name)


@router.get("/projects/{project_id}/corrective-actions", response_model=list[ActionOut])
async def list_actions(project_id: uuid.UUID, user: CurrentUser, session: Session):
    await visible_project(session, user, project_id)
    return await _actions(session, user, Submission.project_id == project_id)


@router.post("/findings/{finding_id}/corrective-actions", response_model=ActionOut, status_code=201)
async def create_action(finding_id: uuid.UUID, data: ActionIn, user: Reviewer, session: Session):
    finding, run, submission, project = await _visible_finding(session, user, finding_id, lock=True)
    if project.status in CLOSED_PROJECT_STATUSES:
        raise api_error(409, "PROJECT_CLOSED", f"The project is {project.status}.")
    if finding.is_dismissed:
        raise api_error(409, "FINDING_DISMISSED", "Restore this finding before adding a corrective action.")
    if await session.get(TeamMember, (project.team_id, data.assigned_to)) is None:
        raise api_error(400, "NOT_A_TEAM_MEMBER", "Corrective actions go to a member of the project team.")
    feedback = await _add_feedback(session, user, data.instruction, run, submission, project, finding)
    action = CorrectiveAction(
        id=uuid.uuid4(), finding_id=finding.id, feedback_id=feedback.id,
        assigned_to=data.assigned_to, status="open", due_at=data.due_at)
    session.add(action)
    await sync_review_status(session, project)
    audit(session, "corrective_action_created", actor=user, project_id=project.id,
          submission_id=submission.id, run_id=run.id, target=("corrective_action", action.id),
          details={"finding_summary": finding.summary})
    await session.commit()
    return (await _actions(session, user, CorrectiveAction.id == action.id))[0]


@router.patch("/corrective-actions/{action_id}", response_model=ActionOut)
async def update_action(action_id: uuid.UUID, data: ActionPatchIn, user: CurrentUser, session: Session):
    action = await session.get(CorrectiveAction, action_id)
    if action is None:
        raise api_error(404, "ACTION_NOT_FOUND", "Corrective action not found.")
    finding, run, submission, project = await _visible_finding(session, user, action.finding_id, lock=True)
    await session.refresh(action)
    if project.status in CLOSED_PROJECT_STATUSES or data.status not in allowed_transitions(user.role, action.status):
        raise api_error(409, "INVALID_TRANSITION",
                        f"This action is '{action.status}' and cannot become '{data.status}'.")
    if data.resolution_submission_id is not None:
        if data.status != "submitted" or not await session.scalar(select(Submission.id).where(
                Submission.id == data.resolution_submission_id, Submission.project_id == project.id)):
            raise api_error(400, "INVALID_RESOLUTION", "Choose one of this project's submissions.")
        action.resolution_submission_id = data.resolution_submission_id
    previous, action.status = action.status, data.status
    action.updated_at = func.now()
    action.closed_at = func.now() if data.status in ("resolved", "rejected") else None
    try:
        await sync_review_status(session, project)
    except IntegrityError as exc:
        raise api_error(409, "ACTION_IN_PROGRESS",
                        "Another action on this finding is already in progress.") from exc
    audit(session, "corrective_action_updated", actor=user, project_id=project.id,
          submission_id=submission.id, run_id=run.id, target=("corrective_action", action.id),
          details={"from": previous, "to": data.status, "finding_summary": finding.summary})
    await session.commit()
    return (await _actions(session, user, CorrectiveAction.id == action_id))[0]
