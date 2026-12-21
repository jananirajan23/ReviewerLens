"""LLMClient factory + cleanup (Phase 1B)."""
from __future__ import annotations

import logging

import pytest

from app.review.llm_client_factory import (
    ReviewLLMClients,
    build_clients_for_run,
    close_review_clients,
)
from app.services.llm_client import LLMClient


class TestFactory:
    def test_three_distinct_instances(self):
        clients = build_clients_for_run()
        try:
            assert id(clients.agent1) != id(clients.av)
            assert id(clients.av) != id(clients.ma)
            assert id(clients.agent1) != id(clients.ma)
        finally:
            close_review_clients(clients)

    def test_two_reviews_do_not_share_instances(self):
        a = build_clients_for_run()
        b = build_clients_for_run()
        try:
            for x in (a.agent1, a.av, a.ma):
                for y in (b.agent1, b.av, b.ma):
                    assert id(x) != id(y)
        finally:
            close_review_clients(a)
            close_review_clients(b)


class TestCleanupLogging:
    def test_close_failure_is_logged_not_swallowed(self, monkeypatch, caplog):
        clients = build_clients_for_run()

        # Replace agent1's underlying groq client with one whose close raises.
        class BoomClient:
            def close(self):
                raise RuntimeError("boom")

        monkeypatch.setattr(clients.agent1, "_client", BoomClient())

        caplog.clear()
        with caplog.at_level(logging.ERROR, logger="app.review.llm_client_factory"):
            close_review_clients(clients)

        # Should contain the traceback-bearing log and still close the others.
        failure_records = [
            r for r in caplog.records if "Failed to close Groq client" in r.message
        ]
        assert failure_records, "Expected a logged failure for agent1 close"
        assert any("agent1" in r.message for r in failure_records)

    def test_missing_underlying_client_logs_warning(self, monkeypatch, caplog):
        clients = build_clients_for_run()
        # Simulate shape drift: remove _client.
        for c in (clients.agent1, clients.av, clients.ma):
            monkeypatch.setattr(c, "_client", None)
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="app.review.llm_client_factory"):
            close_review_clients(clients)
        warnings = [r for r in caplog.records if "has no _client attribute" in r.message]
        assert len(warnings) == 3

    def test_missing_close_method_logs_warning(self, monkeypatch, caplog):
        clients = build_clients_for_run()

        class NoCloseClient:
            pass

        for c in (clients.agent1, clients.av, clients.ma):
            monkeypatch.setattr(c, "_client", NoCloseClient())
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="app.review.llm_client_factory"):
            close_review_clients(clients)
        warnings = [r for r in caplog.records if "has no .close() method" in r.message]
        assert len(warnings) == 3


class TestPartialConstructionCleanup:
    def test_partial_construction_cleans_up(self, monkeypatch):
        """If LLMClient() raises on the 3rd call, the first two must still be
        closed."""
        constructed_so_far = []
        close_count = {"n": 0}

        real_init = LLMClient.__init__
        call_count = {"n": 0}

        def flaky_init(self, *args, **kwargs):
            call_count["n"] += 1
            if call_count["n"] >= 3:
                raise RuntimeError("simulated construction failure on #3")
            real_init(self, *args, **kwargs)
            constructed_so_far.append(self)

        monkeypatch.setattr(LLMClient, "__init__", flaky_init)

        # Monkeypatch close_fn to count invocations rather than actually
        # closing (so this test doesn't depend on groq internals).
        from app.review import llm_client_factory as factory_mod

        def spy_close_one(client, label):
            close_count["n"] += 1

        monkeypatch.setattr(factory_mod, "_close_one", spy_close_one)

        with pytest.raises(RuntimeError, match="simulated construction failure"):
            build_clients_for_run()

        # Two instances were constructed; both should have been closed.
        assert close_count["n"] == 2
