"""LLM clients for background reviews that respect the provider's rate limits.

A review makes about twenty LLM calls, more than small plans allow per
minute, and the Phase 1 client gives up after two retries. Background
reviews have nobody waiting on an open request, so their clients wait as
long as the provider asks. Daily limits still fail at once. The Phase 1
endpoints keep their own clients.
"""
from __future__ import annotations

import time
from typing import Callable

from groq import RateLimitError

from app.auth.settings import platform_settings
from app.review import orchestrator
from app.review.concurrency import is_shutting_down
from app.review.llm_client_factory import ReviewLLMClients
from app.services.llm_client import LLMClient, LLMClientError

_not_before = 0.0  # shared by all clients: monotonic time of the next allowed call


def _retry_after(error: LLMClientError) -> float | None:
    """Seconds to wait, or None when waiting will not help."""
    cause = error.__cause__
    if not isinstance(cause, RateLimitError) or "per day" in str(cause):
        return None
    try:
        return max(1.0, float(cause.response.headers.get("retry-after", 10)))
    except ValueError:
        return 10.0


class PacedLLMClient(LLMClient):
    def __init__(self) -> None:
        super().__init__()
        self._deadline = time.monotonic() + platform_settings.llm_rate_limit_wait_sec

    def chat_json(self, system_prompt: str, user_prompt: str) -> dict:
        global _not_before
        while True:
            while (delay := _not_before - time.monotonic()) > 0 and not is_shutting_down():
                time.sleep(min(delay, 1.0))
            try:
                return super().chat_json(system_prompt, user_prompt)
            except LLMClientError as error:
                wait = _retry_after(error)
                if wait is None or is_shutting_down() or time.monotonic() + wait > self._deadline:
                    raise
                _not_before = max(_not_before, time.monotonic() + wait)


_is_active: Callable[[], bool] = lambda: False


def install(active: Callable[[], bool]) -> None:
    """Give the orchestrator patient clients whenever ``active()``."""
    global _is_active
    _is_active = active
    original = orchestrator.build_clients_for_run
    if getattr(original, "_paces_llm", False):
        return

    def build_clients_for_run() -> ReviewLLMClients:
        if not _is_active():
            return original()
        return ReviewLLMClients(agent1=PacedLLMClient(), av=PacedLLMClient(), ma=PacedLLMClient())
    build_clients_for_run._paces_llm = True
    orchestrator.build_clients_for_run = build_clients_for_run
