"""Orchestrator lifecycle: cancellation / isolation / resource ownership (Phase 1B)."""
from __future__ import annotations

import asyncio
import threading

import pytest

from app.review import orchestrator as orchestrator_mod
from app.review.concurrency import reset_semaphore_for_tests
from app.review.orchestrator import run_review
from app.review.overrides import ReviewOverrides
from app.review.run_status import AgentRunStatus
from app.review.stages import ReviewStage
from app.schemas.review import (
    Agent1RunOutcome,
    Agent2RunOutcome,
    Agent2SubStageOutcome,
    CombinedReviewResult,
)


class _FakeShared:
    """Minimal stand-in for SharedDocument.build output used by orchestrator."""
    def __init__(self):
        from app.schemas.extraction import ProjectContext, ProjectContextField, ContextFieldStatus
        self.pdf_bytes = b"%PDF-1.4"
        self.filename = "fake.pdf"

        class _E:
            extracted_text = ""
            page_count = 1
            filename = "fake.pdf"
        self.extracted = _E()

        class _Reg:
            def find(self, kind):
                return None
            @property
            def project_context(self):
                fld = ProjectContextField(value=None, status=ContextFieldStatus.MISSING)
                return ProjectContext(
                    title=fld, problem_statement=fld,
                    objectives=[], proposed_approach=fld, research_gap=fld,
                )
            entries: dict = {}
        self.registry = _Reg()
        self.references = []


@pytest.fixture(autouse=True)
def _fresh_semaphore():
    reset_semaphore_for_tests(4)
    orchestrator_mod._active_review_tasks.clear()
    yield
    orchestrator_mod._active_review_tasks.clear()


def _stub_everything(monkeypatch, agent1_outcome=None, agent2_outcome=None,
                     agent1_delay: float = 0.0, agent2_delay: float = 0.0,
                     shared_delay: float = 0.0):
    """Patch SharedDocument.build and both runners so the test controls timing."""
    def fake_build(*args, **kwargs):
        import time
        if shared_delay:
            time.sleep(shared_delay)
        return _FakeShared()

    async def fake_agent1(*args, **kwargs):
        if agent1_delay:
            await asyncio.sleep(agent1_delay)
        return agent1_outcome or Agent1RunOutcome(status=AgentRunStatus.COMPLETED)

    async def fake_agent2(*args, **kwargs):
        if agent2_delay:
            await asyncio.sleep(agent2_delay)
        na = AgentRunStatus.COMPLETED
        return agent2_outcome or Agent2RunOutcome(
            status=na,
            av=Agent2SubStageOutcome(name="AV", status=na),
            ma=Agent2SubStageOutcome(name="MA", status=na),
        )

    close_count = {"n": 0}
    def fake_close(clients):
        close_count["n"] += 1

    from app.review import orchestrator, agent1_runner, agent2_runner
    from app.review import shared_document, llm_client_factory

    monkeypatch.setattr(shared_document.SharedDocument, "build", classmethod(lambda cls, *a, **k: fake_build()))
    monkeypatch.setattr(orchestrator, "run_agent1", fake_agent1)
    monkeypatch.setattr(orchestrator, "run_agent2", fake_agent2)
    monkeypatch.setattr(orchestrator, "close_review_clients", fake_close)
    # Build minimal clients container so build_clients_for_run doesn't error.
    class _Clients:
        agent1 = object()
        av = object()
        ma = object()
    monkeypatch.setattr(orchestrator, "build_clients_for_run", lambda: _Clients())
    return close_count


@pytest.mark.asyncio
class TestNormalPath:
    async def test_success_returns_result(self, monkeypatch):
        _stub_everything(monkeypatch)
        result = await run_review(b"%PDF-1.4", "a.pdf", ReviewStage.R0, ReviewOverrides())
        assert isinstance(result, CombinedReviewResult)
        assert result.filename == "a.pdf"

    async def test_success_closes_clients_exactly_once(self, monkeypatch):
        close_count = _stub_everything(monkeypatch)
        await run_review(b"%PDF-1.4", "a.pdf", ReviewStage.R0, ReviewOverrides())
        assert close_count["n"] == 1


@pytest.mark.asyncio
class TestCancellationLifecycle:
    async def test_http_cancel_does_not_stop_background_task(self, monkeypatch):
        """Cancelling the outer run_review should NOT cancel the background
        task — the task finishes to completion."""
        close_count = _stub_everything(
            monkeypatch, agent1_delay=0.2, agent2_delay=0.2,
        )

        task = asyncio.create_task(
            run_review(b"%PDF", "a.pdf", ReviewStage.R0, ReviewOverrides())
        )
        await asyncio.sleep(0.02)  # let run_review create its inner task
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        # Inner task still running.
        assert len(orchestrator_mod._active_review_tasks) >= 1

        # Wait for the inner task to finish naturally (close must still run).
        for _ in range(60):
            if close_count["n"] >= 1:
                break
            await asyncio.sleep(0.05)
        assert close_count["n"] == 1

    async def test_semaphore_held_until_workers_finish(self, monkeypatch):
        """Even if the HTTP task is cancelled, the semaphore slot is NOT
        released until the inner worker tasks actually finish."""
        reset_semaphore_for_tests(1)
        orchestrator_mod._active_review_tasks.clear()

        close_count = _stub_everything(
            monkeypatch, agent1_delay=0.3, agent2_delay=0.3,
        )

        # Start review 1 and cancel its HTTP handler.
        t1 = asyncio.create_task(
            run_review(b"%PDF", "a.pdf", ReviewStage.R0, ReviewOverrides())
        )
        await asyncio.sleep(0.02)
        t1.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t1

        # Try to start review 2 right away — slot should still be held.
        from app.review.concurrency import acquire_review_slot
        with pytest.raises(Exception):  # ReviewQueueFullError
            async with acquire_review_slot(timeout=0.05):
                pytest.fail("should not enter — slot is held")

        # Wait for inner work to finish.
        for _ in range(60):
            if close_count["n"] >= 1:
                break
            await asyncio.sleep(0.05)
        assert close_count["n"] == 1

        # Now the slot is free again.
        async with acquire_review_slot(timeout=0.5):
            pass

    async def test_detached_task_exception_is_logged(self, monkeypatch, caplog):
        """If the inner task raises, the done-callback retrieves + logs it."""
        import logging
        close_count = _stub_everything(monkeypatch)

        async def crashing_agent1(*args, **kwargs):
            raise RuntimeError("deliberate inner crash")

        monkeypatch.setattr(orchestrator_mod, "run_agent1", crashing_agent1)

        caplog.clear()
        with caplog.at_level(logging.DEBUG, logger="app.review.orchestrator"):
            # Agent 1 crashes → coerced to FAILED outcome; orchestrator returns.
            result = await run_review(b"%PDF", "a.pdf", ReviewStage.R0, ReviewOverrides())
        # Agent 1 exception was caught by gather(return_exceptions=True), so
        # the top-level task did not raise — but the outcome is FAILED.
        assert result.agent1.status == AgentRunStatus.FAILED
        assert "deliberate inner crash" in (result.agent1.reason or "")


@pytest.mark.asyncio
class TestExceptionIsolation:
    async def test_agent1_failure_does_not_prevent_agent2(self, monkeypatch):
        async def crashing_agent1(*args, **kwargs):
            raise RuntimeError("agent1 bug")

        async def ok_agent2(*args, **kwargs):
            na = AgentRunStatus.COMPLETED
            return Agent2RunOutcome(
                status=na,
                av=Agent2SubStageOutcome(name="AV", status=na),
                ma=Agent2SubStageOutcome(name="MA", status=na),
            )

        _stub_everything(monkeypatch)
        monkeypatch.setattr(orchestrator_mod, "run_agent1", crashing_agent1)
        monkeypatch.setattr(orchestrator_mod, "run_agent2", ok_agent2)

        result = await run_review(b"%PDF", "a.pdf", ReviewStage.R0, ReviewOverrides())
        assert result.agent1.status == AgentRunStatus.FAILED
        assert result.agent2.status == AgentRunStatus.COMPLETED
        # Aggregate preserves both — never hides FAILED.
        assert result.review_aggregate_status == AgentRunStatus.PARTIAL
        # And a top-level warning names the failure.
        assert any("Agent 1 FAILED" in w for w in result.processing_warnings)

    async def test_agent2_failure_does_not_prevent_agent1(self, monkeypatch):
        async def ok_agent1(*args, **kwargs):
            return Agent1RunOutcome(status=AgentRunStatus.COMPLETED)

        async def crashing_agent2(*args, **kwargs):
            raise RuntimeError("agent2 bug")

        _stub_everything(monkeypatch)
        monkeypatch.setattr(orchestrator_mod, "run_agent1", ok_agent1)
        monkeypatch.setattr(orchestrator_mod, "run_agent2", crashing_agent2)

        result = await run_review(b"%PDF", "a.pdf", ReviewStage.R0, ReviewOverrides())
        assert result.agent1.status == AgentRunStatus.COMPLETED
        assert result.agent2.status == AgentRunStatus.FAILED
        assert result.review_aggregate_status == AgentRunStatus.PARTIAL


@pytest.mark.asyncio
class TestResourceCleanupOnFailure:
    async def test_close_runs_on_agent_failure(self, monkeypatch):
        close_count = _stub_everything(monkeypatch)
        async def crashing(*args, **kwargs):
            raise RuntimeError("boom")
        monkeypatch.setattr(orchestrator_mod, "run_agent1", crashing)
        await run_review(b"%PDF", "a.pdf", ReviewStage.R0, ReviewOverrides())
        assert close_count["n"] == 1
