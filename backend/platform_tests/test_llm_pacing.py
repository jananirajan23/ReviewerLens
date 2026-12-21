"""Waiting for LLM rate limits in background reviews."""
from __future__ import annotations

import asyncio

import groq
import httpx
import pytest

from app.persistence import background, llm_pacing
from app.review import orchestrator
from app.services.llm_client import LLMClient, LLMClientError


def _limited(kind="tokens per minute", retry_after="7"):
    response = httpx.Response(429, headers={"retry-after": retry_after}, request=httpx.Request("POST", "http://llm"))
    error = LLMClientError("LLM API call failed")
    error.__cause__ = groq.RateLimitError(f"Rate limit on {kind}", response=response, body=None)
    return error


@pytest.fixture
def clock(monkeypatch):
    class Clock:
        now, slept = 1000.0, 0.0

        def monotonic(self):
            return self.now

        def sleep(self, seconds):
            self.now += seconds
            self.slept += seconds
    fake = Clock()
    monkeypatch.setattr(llm_pacing, "time", fake)
    monkeypatch.setattr(llm_pacing, "_not_before", 0.0)
    return fake


def _answers(monkeypatch, *answers):
    queue = list(answers)

    def chat_json(self, system_prompt, user_prompt):
        answer = queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(LLMClient, "chat_json", chat_json)
    return queue


def test_waits_for_per_minute_limits(monkeypatch, clock):
    _answers(monkeypatch, _limited(), _limited(retry_after="3"), {"ok": True})
    assert llm_pacing.PacedLLMClient().chat_json("s", "u") == {"ok": True}
    assert clock.slept == pytest.approx(10)


@pytest.mark.parametrize("error", [_limited("requests per day"), LLMClientError("not JSON")])
def test_does_not_wait_when_it_cannot_help(monkeypatch, clock, error):
    _answers(monkeypatch, error)
    with pytest.raises(LLMClientError):
        llm_pacing.PacedLLMClient().chat_json("s", "u")
    assert clock.slept == 0


def test_total_wait_is_bounded(monkeypatch, clock):
    monkeypatch.setattr(llm_pacing.platform_settings, "llm_rate_limit_wait_sec", 60)
    _answers(monkeypatch, *(_limited(retry_after="25") for _ in range(9)))
    with pytest.raises(LLMClientError):
        llm_pacing.PacedLLMClient().chat_json("s", "u")
    assert clock.slept <= 60


def test_only_background_reviews_use_patient_clients(monkeypatch):
    seen = []

    async def fake_run_review():
        await asyncio.create_task(asyncio.sleep(0))
        clients = orchestrator.build_clients_for_run()
        seen.append(type(clients.agent1))
    monkeypatch.setattr(orchestrator, "build_clients_for_run", orchestrator.build_clients_for_run)
    monkeypatch.setattr(orchestrator, "run_review", fake_run_review)

    async def both():
        await background.run_review()
        await fake_run_review()
    asyncio.run(both())
    assert seen == [llm_pacing.PacedLLMClient, LLMClient]
