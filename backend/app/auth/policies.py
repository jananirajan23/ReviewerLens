"""Single authority for access and stage-progression rules (design §9.1, §10.5).

``load_stage_facts`` + ``stage_locked_reason`` serve both the fast pre-check
and the authoritative check inside a transaction holding the project row lock,
so the two can never disagree.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import and_, exists, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    CorrectiveAction, FacultyScope, Finding, Project, ReviewRun, Submission, TeamMember, User,
)

STAGES: tuple[str, ...] = ("R0", "R1", "R2", "FINAL")
BLOCKING_STATUSES = ("open", "in_progress", "submitted")
PASSING_AGGREGATES = ("completed", "partial", "needs_manual_verification")
CLOSED_PROJECT_STATUSES = ("approved", "archived")


# ── Visibility ───────────────────────────────────────────────────────────────


def visible_projects(user: User):
    """SQL condition limiting ``projects`` to the rows this user may see."""
    if user.role == "admin":
        return true()
    if user.role == "student":
        return exists().where(
            TeamMember.team_id == Project.team_id, TeamMember.user_id == user.id,
        )

    def covers(scope_column, project_column):
        return or_(
            scope_column.is_(None),
            func.lower(func.trim(scope_column)) == func.lower(func.trim(project_column)),
        )

    return exists().where(and_(
        FacultyScope.faculty_id == user.id,
        covers(FacultyScope.department, Project.department),
        covers(FacultyScope.program, Project.program),
    ))


# ── Stage progression ────────────────────────────────────────────────────────


@dataclass
class StageFacts:
    has_passing_run: bool = False
    blocking_actions: int = 0


async def load_stage_facts(
    session: AsyncSession, project_id: uuid.UUID,
) -> dict[str, StageFacts]:
    facts = {stage: StageFacts() for stage in STAGES}
    passing = await session.scalars(
        select(ReviewRun.stage).distinct()
        .join(Submission, Submission.id == ReviewRun.submission_id)
        .where(Submission.project_id == project_id,
               ReviewRun.lifecycle_status == "completed",
               ReviewRun.aggregate_status.in_(PASSING_AGGREGATES))
    )
    for stage in passing:
        facts[stage].has_passing_run = True
    blocking = await session.execute(
        select(ReviewRun.stage, func.count())
        .select_from(CorrectiveAction)
        .join(Finding, Finding.id == CorrectiveAction.finding_id)
        .join(ReviewRun, ReviewRun.id == Finding.run_id)
        .join(Submission, Submission.id == ReviewRun.submission_id)
        .where(Submission.project_id == project_id,
               CorrectiveAction.status.in_(BLOCKING_STATUSES))
        .group_by(ReviewRun.stage)
    )
    for stage, count in blocking:
        facts[stage].blocking_actions = count
    return facts


def stage_locked_reason(
    facts: dict[str, StageFacts], project_status: str, stage: str,
) -> str | None:
    """None when ``stage`` accepts submissions, otherwise the reason it does not."""
    if project_status in CLOSED_PROJECT_STATUSES:
        return f"The project is {project_status}."
    index = STAGES.index(stage)
    if index == 0:
        return None
    previous = STAGES[index - 1]
    if not facts[previous].has_passing_run:
        return f"{previous} needs a completed review first."
    blocked = [s for s in STAGES[:index] if facts[s].blocking_actions]
    if blocked:
        count = sum(facts[s].blocking_actions for s in blocked)
        noun = "action" if count == 1 else "actions"
        return f"{count} corrective {noun} from {', '.join(blocked)} must be closed first."
    if stage == "FINAL" and project_status not in ("in_review", "needs_revision"):
        return "The project is not in review."
    return None


def approval_blocked_reason(
    facts: dict[str, StageFacts], project_status: str, current_stage: str,
) -> str | None:
    if project_status in CLOSED_PROJECT_STATUSES:
        return f"The project is {project_status}."
    if current_stage != "FINAL":
        return "Only a project at the FINAL stage can be approved."
    if not facts["FINAL"].has_passing_run:
        return "FINAL needs a completed review first."
    count = sum(f.blocking_actions for f in facts.values())
    if count:
        noun = "action" if count == 1 else "actions"
        return f"{count} corrective {noun} must be closed first."
    return None


# ── Corrective-action workflow (design §4.18) ────────────────────────────────

_STUDENT_TRANSITIONS = {"open": ("in_progress",), "in_progress": ("submitted",)}
_FACULTY_TRANSITIONS = {
    "open": ("resolved", "rejected"),
    "in_progress": ("resolved", "rejected"),
    "submitted": ("resolved", "open", "rejected"),
}


def allowed_transitions(role: str, status: str) -> list[str]:
    table = _STUDENT_TRANSITIONS if role == "student" else _FACULTY_TRANSITIONS
    return list(table.get(status, ()))
