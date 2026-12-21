"""
Phase 2 PR-2 — ORM models.

Importing this package registers every mapper against
``app.db.base.Base.metadata``. Alembic's ``env.py`` imports it so
``target_metadata`` sees the complete 18-table scaffold.
"""
from __future__ import annotations

from app.db.models.feedback import CorrectiveAction, FacultyFeedback, Finding
from app.db.models.identity import FacultyScope, Team, TeamMember, User
from app.db.models.project import Project, StageMatrix
from app.db.models.review import (
    Agent1Result,
    Agent2AvResult,
    Agent2MaResult,
    ReviewRun,
    RunClaim,
    Submission,
)
from app.db.models.system import AuditLog, RefreshToken, SystemBootstrapState

__all__ = [
    # identity
    "User",
    "Team",
    "TeamMember",
    "FacultyScope",
    # project / stage
    "Project",
    "StageMatrix",
    # review workflow
    "Submission",
    "ReviewRun",
    "RunClaim",
    "Agent1Result",
    "Agent2AvResult",
    "Agent2MaResult",
    # feedback
    "Finding",
    "FacultyFeedback",
    "CorrectiveAction",
    # system
    "AuditLog",
    "RefreshToken",
    "SystemBootstrapState",
]
