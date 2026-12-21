"""
LLMClient factory + cleanup (Phase 1B).

Per-review, per-runner LLMClient instances. This eliminates reliance on
undocumented Groq-SDK shared-instance thread safety: each of Agent 1, AV
and MA receives its own LLMClient (and therefore its own Groq instance
and its own httpx.Client connection pool).

Construction may fail (e.g. a Settings load error during __init__);
build_clients_for_run() is responsible for cleaning up any instances
already built if a later construction raises.

Cleanup reaches Groq's public .close() method through the verified path
`LLMClient._client.close()`. Failures are logged (with traceback) and do
not prevent the other closes from running.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

from app.services.llm_client import LLMClient

logger = logging.getLogger(__name__)


@dataclass
class ReviewLLMClients:
    agent1: LLMClient
    av: LLMClient
    ma: LLMClient


def build_clients_for_run() -> ReviewLLMClients:
    """Build three fresh LLMClient instances.

    If any construction raises, cleanly close the instances already built
    before re-raising. No partially-constructed state is leaked.
    """
    agent1: Optional[LLMClient] = None
    av: Optional[LLMClient] = None
    ma: Optional[LLMClient] = None
    try:
        agent1 = LLMClient()
        av = LLMClient()
        ma = LLMClient()
        return ReviewLLMClients(agent1=agent1, av=av, ma=ma)
    except Exception:
        # Partial construction cleanup. Order does not matter for close.
        for built, label in ((agent1, "agent1"), (av, "agent2.av"), (ma, "agent2.ma")):
            if built is not None:
                _close_one(built, label)
        raise


def close_review_clients(clients: ReviewLLMClients) -> None:
    """Close all three clients, logging each outcome. Never raises."""
    _close_one(clients.agent1, "agent1")
    _close_one(clients.av,     "agent2.av")
    _close_one(clients.ma,     "agent2.ma")


def _close_one(client: LLMClient, label: str) -> None:
    groq_instance = getattr(client, "_client", None)
    if groq_instance is None:
        logger.warning(
            "LLMClient[%s] has no _client attribute; skipping close. "
            "Groq SDK may have changed shape — investigate.", label,
        )
        return
    close_fn = getattr(groq_instance, "close", None)
    if close_fn is None:
        logger.warning(
            "Groq client for %s has no .close() method; skipping close. "
            "Groq SDK may have changed shape — investigate.", label,
        )
        return
    try:
        close_fn()
        logger.debug("Closed Groq client for %s", label)
    except Exception:
        # Full traceback, not swallowed.
        logger.exception("Failed to close Groq client for %s", label)
