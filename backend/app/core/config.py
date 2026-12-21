"""
Application configuration loaded from environment variables / .env file.

Settings are grouped by the gate that introduced them.
Gate 1 settings are unchanged.
Gate 2 adds LLM provider settings, metadata API settings, and scoring weights.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",        # silently ignore unknown env vars from .env
    )

    # ── Application (Gate 1) ──────────────────────────────────────────────────
    app_env: str = "development"
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    log_level: str = "INFO"

    # ── Upload limits (Gate 1) ────────────────────────────────────────────────
    max_upload_size_bytes: int = 52_428_800  # 50 MB

    # ── LLM provider (Gate 2) ─────────────────────────────────────────────────
    # The LLM client uses the Groq API.
    # Groq provides ultra-fast inference via their LPU architecture.
    llm_api_key: str = ""
    llm_model: str = "openai/gpt-oss-120b"  # Default Groq model (131k context)
    llm_temperature: float = 0.0       # determinism for analysis tasks
    llm_max_tokens: int = 4096

    # ── External metadata API (Gate 2) ────────────────────────────────────────
    # Semantic Scholar is used by default (free, no key required for basic use).
    # Override METADATA_PROVIDER to swap providers without code changes.
    # Supported values: "semantic_scholar" | "none"
    metadata_provider: str = "semantic_scholar"
    metadata_api_base_url: str = "https://api.semanticscholar.org/graph/v1"
    # Optional Semantic Scholar API key (raises rate limit from 100 to 1000 req/s)
    semantic_scholar_api_key: str = ""

    # ── Scoring weights (Gate 2) ──────────────────────────────────────────────
    # Implementation decision (documented):
    # No weights were specified in the Gate 2 requirements.
    # The following initial weights were chosen to reflect the relative
    # importance of each dimension in a typical academic literature review.
    # They are deliberately exposed here so they can be adjusted without
    # touching any analysis code.
    #
    # Weights must sum to 1.0.  The scoring engine validates this at startup.
    score_weight_relevance: float = 0.30
    score_weight_recency: float = 0.15
    score_weight_topic_coverage: float = 0.20
    score_weight_objective_alignment: float = 0.25
    score_weight_research_gap: float = 0.10

    # Score scale: 0–100
    score_min: float = 0.0
    score_max: float = 100.0

    # ── Review orchestration (Phase 1B) ───────────────────────────────────────
    # Process-local upper bound on concurrent /api/reviews/preview runs.
    # See docs/PHASE_1B_REPORT.md §"Concurrency scope" for cross-process notes.
    review_max_concurrent: int = 4
    # Seconds to wait for a review slot before HTTP 503 REVIEW_QUEUE_FULL.
    review_queue_timeout_sec: float = 30.0
    # Seconds to wait for in-flight reviews during graceful shutdown.
    # On timeout: unfinished reviews are NOT cancelled; they continue on
    # the loop until the process host tears it down. See orchestrator.py.
    review_shutdown_timeout_sec: float = 30.0

    # phase:begin phase2_pr1_database_settings
    # ── Phase 2 PR-1 — Database infrastructure ──────────────────────────────
    # Empty database_url means "Phase 2 is not configured"; Phase 1
    # endpoints continue to work verbatim, and the Phase 2 lifespan hook
    # skips engine construction. Set DATABASE_URL to an asyncpg URL
    # (e.g. postgresql+asyncpg://user:pw@host/db) to enable Phase 2 paths.
    database_url: str = ""
    database_pool_size: int = 5
    database_max_overflow: int = 5
    database_pool_timeout_sec: float = 30.0
    database_pool_recycle_sec: int = 1800
    database_pool_pre_ping: bool = True
    database_echo_sql: bool = False
    database_connect_timeout_sec: float = 10.0
    # phase:end phase2_pr1_database_settings


# Single shared instance — import this wherever settings are needed.
settings = Settings()
