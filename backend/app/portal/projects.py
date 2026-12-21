"""Teams, projects, stage progression and the project timeline."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal, Optional

from fastapi import APIRouter, Response
from pydantic import BaseModel, EmailStr, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.policies import (
    BLOCKING_STATUSES, CLOSED_PROJECT_STATUSES, STAGES, approval_blocked_reason, load_stage_facts,
    stage_locked_reason, visible_projects,
)
from app.db.models import (
    AuditLog, CorrectiveAction, Finding, Project, ReviewRun, StageMatrix, Submission, Team,
    TeamMember, User,
)
from app.portal.common import CurrentUser, Reviewer, Session, Student, api_error, audit, visible_project

router = APIRouter(tags=["projects"])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
OptionalName = Annotated[str, StringConstraints(strip_whitespace=True, max_length=128)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=256)]
Stage = Literal["R0", "R1", "R2", "FINAL"]
ProjectStatus = Literal["draft", "in_review", "needs_revision", "approved", "archived"]


# ── Schemas ──────────────────────────────────────────────────────────────────


class TeamIn(BaseModel):
    name: Name


class MemberIn(BaseModel):
    email: EmailStr


class ProjectIn(BaseModel):
    title: Title
    department: Optional[OptionalName] = None
    program: Optional[OptionalName] = None


class ProjectPatchIn(BaseModel):
    title: Optional[Title] = None
    department: Optional[OptionalName] = None
    program: Optional[OptionalName] = None


class MemberOut(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    joined_at: datetime


class TeamOut(BaseModel):
    id: uuid.UUID
    name: str
    created_by: uuid.UUID
    members: list[MemberOut]


class StageOut(BaseModel):
    stage: Stage
    order_index: int
    agent1: bool
    agent2_av: bool
    agent2_ma: bool
    unlocked: bool
    locked_reason: Optional[str]
    submission_count: int
    latest_run_id: Optional[uuid.UUID]
    latest_lifecycle: Optional[str]
    latest_aggregate: Optional[str]
    blocking_actions: int


class ProjectSummaryOut(BaseModel):
    id: uuid.UUID
    title: str
    status: ProjectStatus
    current_stage: Stage
    department: Optional[str]
    program: Optional[str]
    team_id: uuid.UUID
    team_name: str
    open_actions: int
    latest_submission_at: Optional[datetime]
    created_at: datetime


class ProjectOut(ProjectSummaryOut):
    team: TeamOut
    stages: list[StageOut]
    next_stage: Optional[Stage]
    can_advance: bool
    can_approve: bool
    progression_note: Optional[str]


class WorkspaceOut(BaseModel):
    team: Optional[TeamOut]
    project: Optional[ProjectOut]


class TimelineOut(BaseModel):
    id: uuid.UUID
    action: str
    actor_name: Optional[str]
    created_at: datetime
    submission_id: Optional[uuid.UUID]
    run_id: Optional[uuid.UUID]
    details: Optional[dict[str, Any]]


# ── Reading ──────────────────────────────────────────────────────────────────


async def team_out(session: AsyncSession, team: Team) -> TeamOut:
    rows = await session.execute(
        select(User, TeamMember.joined_at).join(TeamMember, TeamMember.user_id == User.id)
        .where(TeamMember.team_id == team.id).order_by(TeamMember.joined_at, User.display_name))
    return TeamOut(id=team.id, name=team.name, created_by=team.created_by, members=[
        MemberOut(id=u.id, email=u.email, display_name=u.display_name, joined_at=joined)
        for u, joined in rows
    ])


def _summary_query():
    actions = (
        select(func.count()).select_from(CorrectiveAction)
        .join(Finding, Finding.id == CorrectiveAction.finding_id)
        .join(ReviewRun, ReviewRun.id == Finding.run_id)
        .join(Submission, Submission.id == ReviewRun.submission_id)
        .where(Submission.project_id == Project.id, CorrectiveAction.status.in_(BLOCKING_STATUSES))
        .correlate(Project).scalar_subquery())
    latest = (select(func.max(Submission.submitted_at)).where(Submission.project_id == Project.id)
              .correlate(Project).scalar_subquery())
    return select(Project, Team, actions, latest).join(Team, Team.id == Project.team_id)


def _summary_fields(project: Project, team: Team, actions: int, latest: datetime | None) -> dict:
    return dict(
        id=project.id, title=project.title, status=project.status,
        current_stage=project.current_stage, department=project.department,
        program=project.program, team_id=team.id, team_name=team.name,
        open_actions=actions, latest_submission_at=latest, created_at=project.created_at)


async def project_out(session: AsyncSession, project_id: uuid.UUID) -> ProjectOut:
    project, team, actions, latest = (await session.execute(
        _summary_query().where(Project.id == project_id))).one()
    facts = await load_stage_facts(session, project.id)
    runs: dict[str, list[ReviewRun]] = {stage: [] for stage in STAGES}
    for run in await session.scalars(
        select(ReviewRun).join(Submission, Submission.id == ReviewRun.submission_id)
        .where(Submission.project_id == project.id).order_by(Submission.attempt_no)
    ):
        runs[run.stage].append(run)

    stages = []
    for row in await session.scalars(select(StageMatrix).order_by(StageMatrix.order_index)):
        reason = stage_locked_reason(facts, project.status, row.stage)
        last = runs[row.stage][-1] if runs[row.stage] else None
        stages.append(StageOut(
            stage=row.stage, order_index=row.order_index, agent1=row.agent1_applicable,
            agent2_av=row.agent2_av_applicable, agent2_ma=row.agent2_ma_applicable,
            unlocked=reason is None, locked_reason=reason, submission_count=len(runs[row.stage]),
            latest_run_id=last.id if last else None,
            latest_lifecycle=last.lifecycle_status if last else None,
            latest_aggregate=last.aggregate_status if last else None,
            blocking_actions=facts[row.stage].blocking_actions))

    index = STAGES.index(project.current_stage)
    next_stage = STAGES[index + 1] if index + 1 < len(STAGES) else None
    note = (stage_locked_reason(facts, project.status, next_stage) if next_stage
            else approval_blocked_reason(facts, project.status, project.current_stage))
    return ProjectOut(
        **_summary_fields(project, team, actions, latest), team=await team_out(session, team),
        stages=stages, next_stage=next_stage, can_advance=bool(next_stage) and note is None,
        can_approve=next_stage is None and note is None, progression_note=note)


@router.get("/my/workspace", response_model=WorkspaceOut)
async def workspace(user: Student, session: Session):
    team = await session.scalar(
        select(Team).join(TeamMember, TeamMember.team_id == Team.id)
        .where(TeamMember.user_id == user.id))
    if team is None:
        return WorkspaceOut(team=None, project=None)
    project_id = await session.scalar(select(Project.id).where(Project.team_id == team.id))
    return WorkspaceOut(
        team=await team_out(session, team),
        project=await project_out(session, project_id) if project_id else None)


@router.get("/projects", response_model=list[ProjectSummaryOut])
async def list_projects(
    user: CurrentUser, session: Session,
    status: Optional[ProjectStatus] = None, stage: Optional[Stage] = None,
):
    query = _summary_query().where(visible_projects(user)).order_by(Project.updated_at.desc())
    if status:
        query = query.where(Project.status == status)
    if stage:
        query = query.where(Project.current_stage == stage)
    return [ProjectSummaryOut(**_summary_fields(*row)) for row in await session.execute(query)]


@router.get("/projects/{project_id}", response_model=ProjectOut)
async def get_project(project_id: uuid.UUID, user: CurrentUser, session: Session):
    await visible_project(session, user, project_id)
    return await project_out(session, project_id)


# Reviewer-only bookkeeping (e.g. scopes) never carries a project id.
@router.get("/projects/{project_id}/timeline", response_model=list[TimelineOut])
async def timeline(project_id: uuid.UUID, user: CurrentUser, session: Session):
    await visible_project(session, user, project_id)
    rows = await session.execute(
        select(AuditLog, User.display_name).outerjoin(User, User.id == AuditLog.actor_id)
        .where(AuditLog.project_id == project_id, AuditLog.action != "run_enqueue_requested")
        .order_by(AuditLog.created_at.desc()).limit(200))
    return [TimelineOut(
        id=event.id, action=event.action, actor_name=name, created_at=event.created_at,
        submission_id=event.submission_id, run_id=event.run_id, details=event.details_json,
    ) for event, name in rows]


# ── Teams ────────────────────────────────────────────────────────────────────


async def _add_member(session: AsyncSession, team_id: uuid.UUID, user: User) -> None:
    session.add(TeamMember(team_id=team_id, user_id=user.id))
    try:
        await session.flush()
    except IntegrityError as exc:
        raise api_error(409, "ALREADY_IN_TEAM", "This student already belongs to a team.") from exc


@router.post("/teams", response_model=TeamOut, status_code=201)
async def create_team(data: TeamIn, user: Student, session: Session):
    if await session.scalar(select(TeamMember.team_id).where(TeamMember.user_id == user.id)):
        raise api_error(409, "ALREADY_IN_TEAM", "You already belong to a team.")
    team = Team(id=uuid.uuid4(), name=data.name, created_by=user.id, is_active=True)
    session.add(team)
    try:
        await session.flush()
    except IntegrityError as exc:
        raise api_error(409, "TEAM_NAME_TAKEN", "Another team already uses this name.") from exc
    await _add_member(session, team.id, user)
    audit(session, "team_created", actor=user, target=("team", team.id), details={"name": team.name})
    await session.commit()
    return await team_out(session, team)


async def _own_team(session: AsyncSession, user: User, team_id: uuid.UUID) -> Team:
    team = await session.scalar(
        select(Team).join(TeamMember, TeamMember.team_id == Team.id)
        .where(Team.id == team_id, TeamMember.user_id == user.id).with_for_update(of=Team))
    if team is None:
        raise api_error(404, "TEAM_NOT_FOUND", "Team not found.")
    return team


@router.post("/teams/{team_id}/members", response_model=TeamOut)
async def add_member(team_id: uuid.UUID, data: MemberIn, user: Student, session: Session):
    team = await _own_team(session, user, team_id)
    if team.created_by != user.id:
        raise api_error(403, "FORBIDDEN", "Only the team's creator can add members.")
    member = await session.scalar(select(User).where(
        User.email == data.email, User.role == "student", User.is_active.is_(True)))
    if member is None:
        raise api_error(404, "STUDENT_NOT_FOUND", "No student account uses this e-mail. Ask them to register first.")
    await _add_member(session, team.id, member)
    audit(session, "team_member_added", actor=user, target=("team", team.id),
          project_id=await session.scalar(select(Project.id).where(Project.team_id == team.id)),
          details={"member": member.display_name})
    await session.commit()
    return await team_out(session, team)


@router.delete("/teams/{team_id}/members/{member_id}", status_code=204)
async def remove_member(team_id: uuid.UUID, member_id: uuid.UUID, user: Student, session: Session):
    team = await _own_team(session, user, team_id)
    if member_id != user.id and team.created_by != user.id:
        raise api_error(403, "FORBIDDEN", "Only the team's creator can remove other members.")
    if member_id == team.created_by:
        raise api_error(409, "CREATOR_CANNOT_LEAVE", "The team's creator cannot leave the team.")
    membership = await session.get(TeamMember, (team_id, member_id))
    if membership is None:
        raise api_error(404, "MEMBER_NOT_FOUND", "This student is not in the team.")
    project_id = await session.scalar(select(Project.id).where(Project.team_id == team_id))
    if project_id and await session.scalar(
        select(CorrectiveAction.id).join(Finding, Finding.id == CorrectiveAction.finding_id)
        .join(ReviewRun, ReviewRun.id == Finding.run_id)
        .join(Submission, Submission.id == ReviewRun.submission_id)
        .where(Submission.project_id == project_id, CorrectiveAction.assigned_to == member_id,
               CorrectiveAction.status.in_(BLOCKING_STATUSES)).limit(1)
    ):
        raise api_error(409, "MEMBER_HAS_ACTIONS", "This student still has open corrective actions.")
    member = await session.get(User, member_id)
    await session.delete(membership)
    audit(session, "team_member_removed", actor=user, project_id=project_id,
          target=("team", team_id), details={"member": member.display_name})
    await session.commit()
    return Response(status_code=204)


# ── Projects ─────────────────────────────────────────────────────────────────


@router.post("/projects", response_model=ProjectOut, status_code=201)
async def create_project(data: ProjectIn, user: Student, session: Session):
    team_id = await session.scalar(select(TeamMember.team_id).where(TeamMember.user_id == user.id))
    if team_id is None:
        raise api_error(409, "NO_TEAM", "Create or join a team first.")
    project = Project(
        id=uuid.uuid4(), team_id=team_id, title=data.title, status="draft", current_stage="R0",
        department=data.department or None, program=data.program or None)
    session.add(project)
    try:
        await session.flush()
    except IntegrityError as exc:
        raise api_error(409, "PROJECT_EXISTS", "Your team already has a project.") from exc
    audit(session, "project_created", actor=user, project_id=project.id, details={"title": project.title})
    await session.commit()
    return await project_out(session, project.id)


@router.patch("/projects/{project_id}", response_model=ProjectOut)
async def update_project(project_id: uuid.UUID, data: ProjectPatchIn, user: CurrentUser, session: Session):
    """Department and program decide which faculty see the project, so students
    can only change details before the first submission."""
    if user.role == "faculty":
        raise api_error(403, "FORBIDDEN", "Your account cannot do this.")
    project = await visible_project(session, user, project_id, lock=True)
    if user.role == "student" and project.status != "draft":
        raise api_error(409, "PROJECT_LOCKED", "Project details are fixed after the first submission.")
    changes = data.model_dump(exclude_unset=True)
    if "title" in changes and changes["title"] is None:
        del changes["title"]
    for field, value in changes.items():
        setattr(project, field, value or None)
    project.updated_at = func.now()
    audit(session, "project_updated", actor=user, project_id=project.id, details=changes)
    await session.commit()
    return await project_out(session, project_id)


async def sync_review_status(session: AsyncSession, project: Project) -> None:
    """Open corrective actions put a project in ``needs_revision``; closing
    the last one returns it to ``in_review``. Call with the project locked."""
    if project.status in CLOSED_PROJECT_STATUSES:
        return
    await session.flush()
    facts = await load_stage_facts(session, project.id)
    blocking = any(f.blocking_actions for f in facts.values())
    project.status = "needs_revision" if blocking else "in_review"
    project.updated_at = func.now()


@router.post("/projects/{project_id}/advance", response_model=ProjectOut)
async def advance(project_id: uuid.UUID, user: Reviewer, session: Session):
    project = await visible_project(session, user, project_id, lock=True)
    index = STAGES.index(project.current_stage)
    if index + 1 == len(STAGES):
        raise api_error(409, "ALREADY_FINAL", "The project is already at the FINAL stage.")
    target = STAGES[index + 1]
    facts = await load_stage_facts(session, project.id)
    if reason := stage_locked_reason(facts, project.status, target):
        raise api_error(409, "STAGE_NOT_UNLOCKED", reason)
    audit(session, "stage_advanced", actor=user, project_id=project.id,
          details={"from": project.current_stage, "to": target})
    project.current_stage = target
    project.updated_at = func.now()
    await session.commit()
    return await project_out(session, project_id)


@router.post("/projects/{project_id}/approve", response_model=ProjectOut)
async def approve(project_id: uuid.UUID, user: Reviewer, session: Session):
    project = await visible_project(session, user, project_id, lock=True)
    facts = await load_stage_facts(session, project.id)
    if reason := approval_blocked_reason(facts, project.status, project.current_stage):
        raise api_error(409, "APPROVAL_BLOCKED", reason)
    project.status = "approved"
    project.updated_at = func.now()
    audit(session, "project_approved", actor=user, project_id=project.id)
    await session.commit()
    return await project_out(session, project_id)
