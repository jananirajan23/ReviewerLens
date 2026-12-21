"""Shared request dependencies, error shape and audit helper."""
from __future__ import annotations

import uuid
from typing import Annotated, AsyncGenerator

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.policies import visible_projects
from app.auth.security import InvalidToken, decode_access_token
from app.db.engine import engine_available
from app.db.models import AuditLog, Project, User
from app.db.session import get_sessionmaker


def api_error(status: int, error_code: str, detail: str) -> HTTPException:
    """The error body shape shared with the Phase 1 endpoints."""
    return HTTPException(status, {"detail": detail, "error_code": error_code})


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    if not engine_available():
        raise api_error(503, "DATABASE_UNAVAILABLE", "The database is not available.")
    async with get_sessionmaker()() as session:
        try:
            yield session
        except BaseException:
            await session.rollback()
            raise


Session = Annotated[AsyncSession, Depends(get_session)]


async def current_user(request: Request, session: Session) -> User:
    unauthenticated = api_error(401, "NOT_AUTHENTICATED", "Sign in to continue.")
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise unauthenticated
    try:
        claims = decode_access_token(token)
    except InvalidToken as exc:
        raise unauthenticated from exc
    user = await session.get(User, claims["sub"])
    if user is None or not user.is_active or user.role != claims.get("role"):
        raise unauthenticated
    # Tokens issued before a password change stop working immediately.
    if user.password_updated_at and claims["iat"] < int(user.password_updated_at.timestamp()):
        raise unauthenticated
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def require_role(*roles: str):
    async def check(user: CurrentUser) -> User:
        if user.role not in roles:
            raise api_error(403, "FORBIDDEN", "Your account cannot do this.")
        return user
    return check


Student = Annotated[User, Depends(require_role("student"))]
Reviewer = Annotated[User, Depends(require_role("faculty", "admin"))]
Admin = Annotated[User, Depends(require_role("admin"))]


async def visible_project(
    session: AsyncSession, user: User, project_id: uuid.UUID, *, lock: bool = False,
) -> Project:
    """Load a project the user may see, or 404. ``lock`` takes the per-project
    row lock that serialises stage and corrective-action decisions (§9.1)."""
    query = select(Project).where(Project.id == project_id, visible_projects(user))
    if lock:
        query = query.with_for_update(of=Project).execution_options(populate_existing=True)
    project = await session.scalar(query)
    if project is None:
        raise api_error(404, "PROJECT_NOT_FOUND", "Project not found.")
    return project


def audit(
    session: AsyncSession, action: str, *, actor: User | None = None,
    project_id: uuid.UUID | None = None, submission_id: uuid.UUID | None = None,
    run_id: uuid.UUID | None = None, target: tuple[str, uuid.UUID] | None = None,
    details: dict | None = None,
) -> None:
    session.add(AuditLog(
        actor_id=actor.id if actor else None, action=action, project_id=project_id,
        submission_id=submission_id, run_id=run_id,
        target_type=target[0] if target else None,
        target_id=target[1] if target else None,
        details_json=details or {},
    ))
