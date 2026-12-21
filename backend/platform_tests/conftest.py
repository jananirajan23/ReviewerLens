"""Fixtures for the platform tests, which run against a real PostgreSQL server.

TEST_DATABASE_URL (environment or backend/.env) names a database on a server
where the role may create databases. Each pytest process creates, migrates and
drops its own, so test files can run in parallel. The Phase 1 agents are
replaced by ``FakeReview``; no test calls an LLM.
"""
from __future__ import annotations

import asyncio
import itertools
import os
import subprocess
import sys
import time
from pathlib import Path

import asyncpg
import fitz
import pytest
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url

from app.review.aggregation import aggregate_statuses
from app.review.run_status import AgentRunStatus as S
from app.schemas.review import (
    Agent1PreviewPayload, Agent1RunOutcome, Agent2AvPayload, Agent2RunOutcome,
    Agent2SubStageOutcome, CombinedReviewResult, ModuleAlignmentResult,
)

BACKEND = Path(__file__).resolve().parents[1]
PASSWORD = "correct-horse-battery"
_counter = itertools.count(1)


def _admin_execute(url, statement: str) -> None:
    async def go():
        conn = await asyncpg.connect(
            host=url.host, port=url.port, user=url.username, password=url.password,
            database=url.database)
        try:
            await conn.execute(statement)
        finally:
            await conn.close()
    asyncio.run(go())


@pytest.fixture(scope="session")
def database_url():
    base = os.environ.get("TEST_DATABASE_URL") or dotenv_values(BACKEND / ".env").get("TEST_DATABASE_URL")
    if not base:
        pytest.skip("TEST_DATABASE_URL is not set")
    base_url = make_url(base)
    name = f"{base_url.database}_{os.getpid()}"
    _admin_execute(base_url, f'CREATE DATABASE "{name}"')
    url = base_url.set(database=name).render_as_string(hide_password=False)
    try:
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND,
                       env={**os.environ, "DATABASE_URL": url}, check=True, capture_output=True)
        yield url
    finally:
        _admin_execute(base_url, f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


# ── Fake agents ──────────────────────────────────────────────────────────────


def literature_payload(support: str = "none", text: str = "Detect faults early") -> Agent1PreviewPayload:
    return Agent1PreviewPayload.model_validate({
        "project_title": "Fault detection",
        "citation_extraction": {"citations": [], "total_found": 0},
        "reference_mapping": {"total_references": 0, "total_cited": 0,
                              "total_uncited": 0, "total_unmatched_citations": 0},
        "paper_analyses": [],
        "topic_analysis": {"identified_topics": [], "coverage": []},
        "objective_alignment": {"alignments": [{
            "objective_index": 1, "objective_text": text, "support_level": support,
            "reasoning": "No cited paper addresses it."}]},
        "research_gap": {},
    })


def make_result(stage, filename="report.pdf", agent1=None, av=None, ma=None) -> CombinedReviewResult:
    na = stage == "R0"
    agent1 = agent1 or Agent1RunOutcome(status=S.COMPLETED, result=literature_payload())
    av = av or (Agent2SubStageOutcome(name="AV", status=S.NOT_APPLICABLE) if na else
                Agent2SubStageOutcome(name="AV", status=S.COMPLETED,
                                      av_result=Agent2AvPayload(diagrams_detected=1)))
    ma = ma or (Agent2SubStageOutcome(name="MA", status=S.NOT_APPLICABLE) if na else
                Agent2SubStageOutcome(name="MA", status=S.COMPLETED, ma_result=ModuleAlignmentResult(
                    project_title="Fault detection", objectives=["Detect faults early"],
                    modules=["Sensor gateway"], alignments=[])))
    agent2 = Agent2RunOutcome(status=aggregate_statuses([av.status, ma.status]), av=av, ma=ma)
    return CombinedReviewResult(
        stage=stage, filename=filename, agent1=agent1, agent2=agent2,
        review_aggregate_status=aggregate_statuses([agent1.status, agent2.status]))


class FakeReview:
    """Stands in for the orchestrator. ``handler(stage)`` may return a result
    or raise; ``calls`` records what the worker passed in."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.handler = None
        self.delay = 0.0
        self.calls: list[tuple] = []
        self.kwargs: list[dict] = []

    async def __call__(self, pdf_bytes, filename, stage, overrides, **kwargs):
        self.kwargs.append(kwargs)
        self.calls.append((pdf_bytes, filename, stage.value, overrides))
        if self.delay:
            await asyncio.sleep(self.delay)
        return self.handler(stage.value) if self.handler else make_result(stage.value, filename)


# ── Application ──────────────────────────────────────────────────────────────


class Api:
    """One signed-in person."""

    def __init__(self, client: TestClient, session: dict) -> None:
        self.client, self.user = client, session["user"]
        self.headers = {"Authorization": f"Bearer {session['access_token']}"}

    def __call__(self, method: str, path: str, expect: int = 200, **kwargs):
        response = self.client.request(method, f"/api{path}", headers=self.headers, **kwargs)
        assert response.status_code == expect, response.text
        if expect >= 400:
            return response.json()["detail"]["error_code"]
        return response.json() if response.content else None


def make_pdf(text: str | None = None) -> bytes:
    with fitz.open() as document:
        document.new_page().insert_text((72, 72), text or f"Report {next(_counter)}")
        return document.tobytes()


class Platform:
    def __init__(self, client: TestClient, review: FakeReview, storage_root: Path) -> None:
        self.client, self.review, self.storage_root = client, review, storage_root
        self._admin: Api | None = None

    def run(self, function, *args):
        """Run a coroutine function on the application's event loop."""
        return self.client.portal.call(function, *args)

    def sql(self, statement: str, **params):
        from sqlalchemy import text
        from app.db.engine import get_engine

        async def go():
            async with get_engine().begin() as conn:
                result = await conn.execute(text(statement), params)
                return [tuple(r) for r in result] if result.returns_rows else result.rowcount
        return self.run(go)

    def login(self, email: str, password: str = PASSWORD) -> Api:
        response = self.client.post("/api/auth/login", json={"email": email, "password": password})
        assert response.status_code == 200, response.text
        return Api(self.client, response.json())

    def student(self) -> Api:
        n = next(_counter)
        response = self.client.post("/api/auth/register", json={
            "email": f"student{n}@example.com", "password": PASSWORD, "display_name": f"Student {n}"})
        assert response.status_code == 201, response.text
        return Api(self.client, response.json())

    @property
    def admin(self) -> Api:
        if self._admin is None:
            from app.auth import bootstrap
            # The database outlives one test file, and the first admin is created once.
            if not self.sql("SELECT 1 FROM users WHERE email = 'admin@example.com'"):
                token = self.run(bootstrap.issue_token)
                self.run(bootstrap.claim, "admin@example.com", "Admin", token, PASSWORD)
            self._admin = self.login("admin@example.com")
        return self._admin

    def faculty(self, department: str | None = None) -> Api:
        n = next(_counter)
        user = self.admin("POST", "/admin/users", 201, json={
            "email": f"faculty{n}@example.com", "password": PASSWORD,
            "display_name": f"Faculty {n}", "role": "faculty"})
        if department:
            self.admin("POST", "/admin/faculty-scopes", 201,
                       json={"faculty_id": user["id"], "department": department})
        return self.login(user["email"])

    def project(self, department: str | None = None) -> tuple[Api, dict]:
        student, n = self.student(), next(_counter)
        student("POST", "/teams", 201, json={"name": f"Team {n}"})
        return student, student("POST", "/projects", 201, json={
            "title": f"Project {n}", "department": department or f"Department {n}"})

    def submit(self, student: Api, project_id: str, stage: str, expect: int = 202, pdf=None, **fields):
        return student("POST", "/submissions", expect, data={"project_id": project_id, "stage": stage, **fields},
                       files={"file": ("report.pdf", pdf or make_pdf(), "application/pdf")})

    def wait(self, api: Api, run_id: str, states=("completed", "failed"), timeout: float = 15) -> dict:
        deadline = time.monotonic() + timeout
        while True:
            run = api("GET", f"/review-runs/{run_id}")
            if run["lifecycle_status"] in states:
                return run
            assert time.monotonic() < deadline, f"still {run['lifecycle_status']}"
            time.sleep(0.05)

    def reviewed(self, student: Api, project_id: str, stage: str) -> dict:
        return self.wait(student, self.submit(student, project_id, stage)["run_id"])


@pytest.fixture(scope="module")
def _platform(database_url, tmp_path_factory):
    from app import server
    from app.auth.settings import platform_settings
    from app.core.config import settings
    from app.persistence import worker
    from app.review.concurrency import clear_shutdown_for_tests

    root, review = tmp_path_factory.mktemp("reports"), FakeReview()
    patch = pytest.MonkeyPatch()
    patch.setattr(settings, "database_url", database_url)
    patch.setattr(platform_settings, "report_storage_root", str(root))
    patch.setattr(platform_settings, "auth_jwt_secret", "test-secret-" + "x" * 40)
    patch.setattr(worker, "run_review", review)
    patch.setattr(worker, "POLL_SEC", 0.2)
    try:
        with TestClient(server.app) as client:
            yield Platform(client, review, root)
    finally:
        clear_shutdown_for_tests()
        patch.undo()


@pytest.fixture
def platform(_platform):
    _platform.review.reset()
    _platform.client.cookies.clear()
    yield _platform
    _platform.review.reset()
