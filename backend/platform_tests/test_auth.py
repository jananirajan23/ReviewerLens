"""Accounts, sessions, role checks and administration on PostgreSQL."""
from __future__ import annotations

import asyncio

import pytest

from app.auth import bootstrap, security, sessions
from app.auth.settings import platform_settings
from app.db.session import get_sessionmaker
from platform_tests.conftest import PASSWORD

COOKIE = "rl_refresh"


def _error(response):
    return response.status_code, response.json()["detail"]["error_code"]


def test_register_login_and_me(platform):
    student = platform.student()
    assert student.user["role"] == "student"
    assert student("GET", "/auth/me") == student.user
    # E-mail addresses are case-insensitive (citext).
    email = student.user["email"]
    assert platform.login(email.upper()).user["id"] == student.user["id"]
    duplicate = platform.client.post("/api/auth/register", json={
        "email": email.upper(), "password": PASSWORD, "display_name": "Copy"})
    assert _error(duplicate) == (409, "EMAIL_TAKEN")


def test_registration_cannot_choose_a_role(platform):
    response = platform.client.post("/api/auth/register", json={
        "email": "sneaky@example.com", "password": PASSWORD, "display_name": "Sneaky", "role": "admin"})
    assert response.json()["user"]["role"] == "student"


def test_password_is_stored_hashed_and_wrong_password_rejected(platform):
    student = platform.student()
    [(stored,)] = platform.sql("SELECT password_hash FROM users WHERE id = :id", id=student.user["id"])
    assert stored.startswith("scrypt$") and PASSWORD not in stored
    for email in (student.user["email"], "nobody@example.com"):
        response = platform.client.post("/api/auth/login", json={"email": email, "password": "wrong-password"})
        assert _error(response) == (401, "INVALID_CREDENTIALS")


def test_repeated_failures_are_throttled(platform):
    body = {"email": "throttled@example.com", "password": "wrong-password"}
    from app.portal.accounts import throttle
    for _ in range(throttle.LIMIT):
        throttle.failed(("testclient", body["email"]))
    assert _error(platform.client.post("/api/auth/login", json=body)) == (429, "TOO_MANY_ATTEMPTS")


@pytest.mark.parametrize("header", [None, "Bearer", "Bearer nonsense", "Basic abc", "Bearer a.b.c"])
def test_protected_routes_need_a_valid_token(platform, header):
    response = platform.client.get("/api/projects", headers={"Authorization": header} if header else {})
    assert _error(response) == (401, "NOT_AUTHENTICATED")


def test_access_token_forgery_and_key_rotation(monkeypatch):
    import uuid
    monkeypatch.setattr(platform_settings, "auth_jwt_secret", "a" * 40)
    user_id = uuid.uuid4()
    token = security.create_access_token(user_id, "student")
    assert security.decode_access_token(token)["sub"] == user_id
    head, body, signature = token.split(".")
    unsigned = security._b64(b'{"alg":"none","typ":"JWT","kid":"k1"}')
    for forged in (f"{unsigned}.{body}.", f"{head}.{body}.{signature[:-2]}AA", f"{head}.{body}x.{signature}"):
        with pytest.raises(security.InvalidToken):
            security.decode_access_token(forged)
    # After a rotation the previous key still verifies until it is removed.
    monkeypatch.setattr(platform_settings, "auth_jwt_kid", "k2")
    monkeypatch.setattr(platform_settings, "auth_jwt_secret", "b" * 40)
    with pytest.raises(security.InvalidToken):
        security.decode_access_token(token)
    monkeypatch.setattr(platform_settings, "auth_jwt_previous_kid", "k1")
    monkeypatch.setattr(platform_settings, "auth_jwt_previous_secret", "a" * 40)
    assert security.decode_access_token(token)["sub"] == user_id
    monkeypatch.setattr(platform_settings, "access_token_ttl_sec", -1)
    with pytest.raises(security.InvalidToken):
        security.decode_access_token(security.create_access_token(user_id, "student"))


def test_refresh_rotates_and_reuse_revokes_the_family(platform):
    platform.student()
    client = platform.client
    first = client.cookies[COOKIE]
    assert client.post("/api/auth/refresh").status_code == 200
    second = client.cookies[COOKIE]
    assert second != first
    client.cookies.clear()
    reused = client.post("/api/auth/refresh", headers={"Cookie": f"{COOKIE}={first}"})
    assert _error(reused) == (401, "TOKEN_FAMILY_COMPROMISED")
    after = client.post("/api/auth/refresh", headers={"Cookie": f"{COOKIE}={second}"})
    assert after.status_code == 401


def test_concurrent_refresh_has_one_winner(platform):
    platform.student()
    token = platform.client.cookies[COOKIE]

    async def rotate():
        async with get_sessionmaker()() as session:
            return await sessions.rotate(session, token, None)

    async def race():
        return await asyncio.gather(*(rotate() for _ in range(4)), return_exceptions=True)

    results = platform.run(race)
    assert sum(not isinstance(r, Exception) for r in results) == 1
    assert all(isinstance(r, (tuple, sessions.RefreshRejected)) for r in results)


def test_logout_and_cookie_flags(platform):
    student = platform.student()
    login = platform.client.post("/api/auth/login", json={"email": student.user["email"], "password": PASSWORD})
    cookie = login.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/api/auth" in cookie
    token = platform.client.cookies[COOKIE]
    assert platform.client.post("/api/auth/logout").status_code == 204
    reused = platform.client.post("/api/auth/refresh", headers={"Cookie": f"{COOKIE}={token}"})
    assert reused.status_code == 401


def test_change_password_ends_other_sessions(platform):
    student = platform.student()
    old_refresh = platform.client.cookies[COOKIE]
    assert student("POST", "/auth/change-password", 400, json={
        "current_password": "not-the-password", "new_password": "another-long-one"}) == "INVALID_CREDENTIALS"
    student("POST", "/auth/change-password", json={
        "current_password": PASSWORD, "new_password": "another-long-one"})
    platform.client.cookies.clear()
    stale = platform.client.post("/api/auth/refresh", headers={"Cookie": f"{COOKIE}={old_refresh}"})
    assert stale.status_code == 401
    platform.login(student.user["email"], "another-long-one")


def test_admin_manages_accounts_and_others_cannot(platform):
    student = platform.student()
    assert student("GET", "/admin/users", 403) == "FORBIDDEN"
    assert platform.faculty()("GET", "/admin/users", 403) == "FORBIDDEN"
    admin = platform.admin
    assert admin("PATCH", f"/admin/users/{admin.user['id']}", 409, json={"is_active": False}) == "SELF_CHANGE"
    # Deactivation ends access at once, including for tokens already issued.
    admin("PATCH", f"/admin/users/{student.user['id']}", json={"is_active": False})
    assert student("GET", "/auth/me", 401) == "NOT_AUTHENTICATED"
    admin("PATCH", f"/admin/users/{student.user['id']}", json={"is_active": True, "role": "faculty"})
    assert student("GET", "/auth/me", 401) == "NOT_AUTHENTICATED"  # role changed since issue
    assert platform.login(student.user["email"]).user["role"] == "faculty"


def test_faculty_scopes(platform):
    faculty = platform.faculty("Scope department")
    body = {"faculty_id": faculty.user["id"]}
    admin = platform.admin
    assert admin("POST", "/admin/faculty-scopes", 409, json=body | {"department": "Scope department"}) == "SCOPE_EXISTS"
    assert admin("POST", "/admin/faculty-scopes", 400, json=body | {"department": "  "}) == "EMPTY_SCOPE"
    student = platform.student()
    assert admin("POST", "/admin/faculty-scopes", 400,
                 json={"faculty_id": student.user["id"], "department": "X"}) == "NOT_FACULTY"


def test_bootstrap_works_exactly_once(platform):
    platform.admin  # noqa: B018 - consumes the one-time token
    with pytest.raises(bootstrap.BootstrapError):
        platform.run(bootstrap.issue_token)
    with pytest.raises(bootstrap.BootstrapError):
        platform.run(bootstrap.claim, "other@example.com", "Other", "guess", PASSWORD)
