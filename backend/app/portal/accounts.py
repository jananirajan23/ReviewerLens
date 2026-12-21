"""Sign-in, sessions, and administration of users and faculty scopes."""
from __future__ import annotations

import asyncio
import time
import uuid
from collections import deque
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Cookie, Request, Response
from pydantic import BaseModel, EmailStr, Field, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.auth import sessions
from app.auth.security import create_access_token, hash_password, verify_password
from app.auth.settings import platform_settings
from app.db.models import FacultyScope, TeamMember, User
from app.portal.common import Admin, CurrentUser, Session, api_error, audit

auth_router = APIRouter(prefix="/auth", tags=["auth"])
admin_router = APIRouter(prefix="/admin", tags=["admin"])

COOKIE = "rl_refresh"
Password = Annotated[str, Field(min_length=10, max_length=128)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
OptionalName = Annotated[str, StringConstraints(strip_whitespace=True, max_length=128)]
RefreshCookie = Annotated[Optional[str], Cookie(alias=COOKIE)]


# ── Schemas ──────────────────────────────────────────────────────────────────


class RegisterIn(BaseModel):
    email: EmailStr
    password: Password
    display_name: Name


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: Password


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    role: str
    is_active: bool


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: UserOut


class UserCreateIn(RegisterIn):
    role: Literal["student", "faculty", "admin"]


class UserPatchIn(BaseModel):
    is_active: Optional[bool] = None
    role: Optional[Literal["student", "faculty", "admin"]] = None
    new_password: Optional[Password] = None


class ScopeIn(BaseModel):
    faculty_id: uuid.UUID
    department: Optional[OptionalName] = None
    program: Optional[OptionalName] = None


class ScopeOut(BaseModel):
    id: uuid.UUID
    faculty_id: uuid.UUID
    faculty_name: str
    faculty_email: str
    department: Optional[str]
    program: Optional[str]


def user_out(user: User) -> UserOut:
    return UserOut(id=user.id, email=user.email, display_name=user.display_name,
                   role=user.role, is_active=user.is_active)


# ── Login throttling ─────────────────────────────────────────────────────────


class _Throttle:
    """Per-process limit on failed sign-ins for one address and account."""

    LIMIT, WINDOW_SEC, MAX_KEYS = 10, 300.0, 10_000

    def __init__(self) -> None:
        self._failures: dict[tuple[str, str], deque[float]] = {}

    def check(self, key: tuple[str, str]) -> None:
        recent = self._failures.get(key)
        if recent is None:
            return
        cutoff = time.monotonic() - self.WINDOW_SEC
        while recent and recent[0] < cutoff:
            recent.popleft()
        if not recent:
            del self._failures[key]
        elif len(recent) >= self.LIMIT:
            raise api_error(429, "TOO_MANY_ATTEMPTS", "Too many failed attempts. Try again in a few minutes.")

    def failed(self, key: tuple[str, str]) -> None:
        if len(self._failures) >= self.MAX_KEYS:
            self._failures.clear()
        self._failures.setdefault(key, deque()).append(time.monotonic())

    def succeeded(self, key: tuple[str, str]) -> None:
        self._failures.pop(key, None)


throttle = _Throttle()


# ── Sessions ─────────────────────────────────────────────────────────────────


def _token_response(response: Response, user: User, refresh_token: str) -> TokenOut:
    response.set_cookie(
        COOKIE, refresh_token, max_age=platform_settings.refresh_token_ttl_sec,
        path="/api/auth", httponly=True, samesite="strict",
        secure=platform_settings.is_production,
    )
    response.headers["Cache-Control"] = "no-store"
    return TokenOut(
        access_token=create_access_token(user.id, user.role),
        expires_in=platform_settings.access_token_ttl_sec, user=user_out(user),
    )


async def _create_user(session: Session, data: RegisterIn, role: str) -> User:
    user = User(
        id=uuid.uuid4(), email=data.email, role=role, display_name=data.display_name,
        password_hash=await asyncio.to_thread(hash_password, data.password),
        is_active=True,
    )
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as exc:
        raise api_error(409, "EMAIL_TAKEN", "An account with this e-mail already exists.") from exc
    return user


@auth_router.post("/register", response_model=TokenOut, status_code=201)
async def register(data: RegisterIn, request: Request, response: Response, session: Session):
    """Self-registration creates students. Admins create faculty accounts."""
    user = await _create_user(session, data, "student")
    token = await sessions.open_session(session, user, request.headers.get("user-agent"))
    audit(session, "user_registered", actor=user, target=("user", user.id))
    await session.commit()
    return _token_response(response, user, token)


@auth_router.post("/login", response_model=TokenOut)
async def login(data: LoginIn, request: Request, response: Response, session: Session):
    key = (request.client.host if request.client else "", data.email.lower())
    throttle.check(key)
    user = await session.scalar(select(User).where(User.email == data.email))
    # No transaction stays open during the deliberately slow hash.
    await session.commit()
    valid = await asyncio.to_thread(
        verify_password, data.password, user.password_hash if user else None)
    if not valid or user is None or not user.is_active:
        throttle.failed(key)
        raise api_error(401, "INVALID_CREDENTIALS", "The e-mail or password is incorrect.")
    throttle.succeeded(key)
    token = await sessions.open_session(session, user, request.headers.get("user-agent"))
    await session.commit()
    return _token_response(response, user, token)


@auth_router.post("/refresh", response_model=TokenOut)
async def refresh(request: Request, response: Response, session: Session, token: RefreshCookie = None):
    if not token:
        raise api_error(401, "NOT_AUTHENTICATED", "Sign in to continue.")
    try:
        user, new_token = await sessions.rotate(session, token, request.headers.get("user-agent"))
    except sessions.RefreshRejected as exc:
        raise api_error(401, exc.error_code, "Your session has ended. Sign in again.") from exc
    return _token_response(response, user, new_token)


@auth_router.post("/logout", status_code=204)
async def logout(session: Session, token: RefreshCookie = None):
    if token:
        await sessions.revoke_token(session, token, "logout")
        await session.commit()
    response = Response(status_code=204)
    response.delete_cookie(COOKIE, path="/api/auth", httponly=True, samesite="strict")
    return response


@auth_router.get("/me", response_model=UserOut)
async def me(user: CurrentUser):
    return user_out(user)


@auth_router.post("/change-password", response_model=TokenOut)
async def change_password(
    data: ChangePasswordIn, user: CurrentUser, request: Request, response: Response, session: Session,
):
    if not await asyncio.to_thread(verify_password, data.current_password, user.password_hash):
        raise api_error(400, "INVALID_CREDENTIALS", "The current password is incorrect.")
    await _set_password(session, user, data.new_password)
    token = await sessions.open_session(session, user, request.headers.get("user-agent"))
    audit(session, "password_changed", actor=user, target=("user", user.id))
    await session.commit()
    return _token_response(response, user, token)


async def _set_password(session: Session, user: User, password: str) -> None:
    user.password_hash = await asyncio.to_thread(hash_password, password)
    user.password_updated_at = await session.scalar(select(func.now()))
    user.updated_at = user.password_updated_at
    await sessions.revoke_user(session, user.id, "password_change")


# ── Administration ───────────────────────────────────────────────────────────


@admin_router.get("/users", response_model=list[UserOut])
async def list_users(_: Admin, session: Session):
    return [user_out(u) for u in await session.scalars(select(User).order_by(User.role, User.display_name))]


@admin_router.post("/users", response_model=UserOut, status_code=201)
async def create_user(data: UserCreateIn, admin: Admin, session: Session):
    user = await _create_user(session, data, data.role)
    audit(session, "user_created", actor=admin, target=("user", user.id), details={"role": data.role})
    await session.commit()
    return user_out(user)


@admin_router.patch("/users/{user_id}", response_model=UserOut)
async def update_user(user_id: uuid.UUID, data: UserPatchIn, admin: Admin, session: Session):
    user = await session.get(User, user_id, with_for_update=True)
    if user is None:
        raise api_error(404, "USER_NOT_FOUND", "User not found.")
    if user.id == admin.id:
        raise api_error(409, "SELF_CHANGE", "Another administrator must change your account.")
    changes: dict = {}
    if data.role is not None and data.role != user.role:
        if user.role == "student" and await session.scalar(
                select(TeamMember.team_id).where(TeamMember.user_id == user.id)):
            raise api_error(409, "USER_IN_TEAM", "This student belongs to a team; remove them from it first.")
        if user.role == "faculty" and await session.scalar(
                select(FacultyScope.id).where(FacultyScope.faculty_id == user.id).limit(1)):
            raise api_error(409, "USER_HAS_SCOPES", "Remove this person's faculty access scopes first.")
        changes["role"] = [user.role, data.role]
        user.role = data.role
        await sessions.revoke_user(session, user.id, "role_change")
    if data.new_password is not None:
        await _set_password(session, user, data.new_password)
        changes["password_reset"] = True
    if data.is_active is not None and data.is_active != user.is_active:
        user.is_active = changes["is_active"] = data.is_active
        if not data.is_active:
            await sessions.revoke_user(session, user.id, "admin")
    if changes:
        audit(session, "user_updated", actor=admin, target=("user", user.id), details=changes)
    await session.commit()
    return user_out(user)


def _scope_out(scope: FacultyScope, user: User) -> ScopeOut:
    return ScopeOut(id=scope.id, faculty_id=user.id, faculty_name=user.display_name,
                    faculty_email=user.email, department=scope.department, program=scope.program)


@admin_router.get("/faculty-scopes", response_model=list[ScopeOut])
async def list_scopes(_: Admin, session: Session):
    rows = await session.execute(
        select(FacultyScope, User).join(User, User.id == FacultyScope.faculty_id)
        .order_by(User.display_name, FacultyScope.department, FacultyScope.program))
    return [_scope_out(scope, user) for scope, user in rows]


@admin_router.post("/faculty-scopes", response_model=ScopeOut, status_code=201)
async def create_scope(data: ScopeIn, admin: Admin, session: Session):
    department, program = data.department or None, data.program or None
    if not department and not program:
        raise api_error(400, "EMPTY_SCOPE", "Enter a department, a program, or both.")
    faculty = await session.get(User, data.faculty_id)
    if faculty is None or faculty.role != "faculty":
        raise api_error(400, "NOT_FACULTY", "Access scopes can only be given to faculty accounts.")
    scope = FacultyScope(id=uuid.uuid4(), faculty_id=faculty.id, department=department, program=program)
    session.add(scope)
    try:
        await session.flush()
    except IntegrityError as exc:
        raise api_error(409, "SCOPE_EXISTS", "This person already has that access scope.") from exc
    audit(session, "faculty_scope_added", actor=admin, target=("user", faculty.id),
          details={"department": department, "program": program})
    await session.commit()
    return _scope_out(scope, faculty)


@admin_router.delete("/faculty-scopes/{scope_id}", status_code=204)
async def delete_scope(scope_id: uuid.UUID, admin: Admin, session: Session):
    scope = await session.get(FacultyScope, scope_id)
    if scope is None:
        raise api_error(404, "SCOPE_NOT_FOUND", "Access scope not found.")
    audit(session, "faculty_scope_removed", actor=admin, target=("user", scope.faculty_id),
          details={"department": scope.department, "program": scope.program})
    await session.delete(scope)
    await session.commit()
    return Response(status_code=204)
