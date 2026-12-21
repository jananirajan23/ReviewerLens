"""
ReviewerLens — FastAPI application entry point.

Gate 1: PDF ingestion foundation.

Start the server
────────────────
From the backend/ directory:

    uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

Interactive API docs are then available at:
    http://127.0.0.1:8000/docs      (Swagger UI)
    http://127.0.0.1:8000/redoc     (ReDoc)
"""

import logging
import logging.config
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import agent1, agent2, documents, literature, reviews
from app.core.config import settings
from app.review.orchestrator import drain_active_reviews

# phase:begin phase2_pr1_imports
from app.db.health import check_database_health
from app.db.lifespan import shutdown_database, startup_database
# phase:end phase2_pr1_imports

# ── Logging ───────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=settings.log_level.upper(),
    format="%(asctime)s  %(levelname)-8s  %(name)s — %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


# ── Lifespan ──────────────────────────────────────────────────────────────────


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Handles startup and shutdown events using the modern lifespan API."""
    logger.info(
        "ReviewerLens %s starting — env=%s  host=%s  port=%s",
        app.version,
        settings.app_env,
        settings.app_host,
        settings.app_port,
    )
    # phase:begin phase2_pr1_lifespan_startup
    # Phase 2 PR-1 — build the async engine + sessionmaker when a
    # DATABASE_URL is configured. No-op otherwise, so Phase 1 behaviour
    # (and the test suite running without a DB) is unchanged.
    try:
        await startup_database()
    except Exception:
        # Startup contract: fail the application clearly, not silently.
        logger.exception("Phase 2 database startup failed.")
        raise
    # phase:end phase2_pr1_lifespan_startup
    yield
    logger.info("ReviewerLens shutting down — draining active reviews.")
    try:
        summary = await drain_active_reviews()
        logger.info(
            "Shutdown drain complete: %d/%d review(s) finished%s.",
            summary["completed"], summary["initial"],
            " (after warning threshold)" if summary["warning_logged"] else "",
        )
    except Exception:
        # The lifespan contract must never raise on shutdown.
        logger.exception("Shutdown drain failed; continuing with process exit.")
    # phase:begin phase2_pr1_lifespan_shutdown
    # Phase 2 PR-1 — dispose the engine AFTER the Phase 1 drain so any
    # in-flight review that held a session has finished using it. See
    # docs/PHASE_2_DATABASE_DESIGN.md §11.2.
    try:
        await shutdown_database()
    except Exception:
        logger.exception("Phase 2 database shutdown failed; process will exit.")
    # phase:end phase2_pr1_lifespan_shutdown


# ── Application ───────────────────────────────────────────────────────────────

app = FastAPI(
    title="ReviewerLens",
    description=(
        "AI-assisted capstone project pre-review system.\n\n"
        "**Gate 1** — PDF ingestion and text extraction.\n\n"
        "**Gate 2** — Literature Survey Verification Agent (JSON input).\n\n"
        "**Gate 3** — PDF-first Agent 1 pipeline + professional frontend.\n\n"
        "**Agent 2** — Architecture Diagram Verification (multi-diagram support).\n\n"
        "Agent 3 and the faculty dashboard are not yet implemented."
    ),
    version="0.4.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# ── CORS ──────────────────────────────────────────────────────────────────────
# Allow all origins in development.  Restrict this list when a production
# frontend domain is known.

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.app_env == "development" else [],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers ───────────────────────────────────────────────────────────────────

app.include_router(documents.router, prefix="/api")   # Gate 1
app.include_router(literature.router, prefix="/api")  # Gate 2 JSON
app.include_router(agent1.router, prefix="/api")      # Gate 3 PDF-first
app.include_router(agent2.router, prefix="/api")      # Agent 2 Architecture
app.include_router(reviews.router, prefix="/api")     # Phase 1B multi-stage review

# ── Global exception handler ──────────────────────────────────────────────────
# Ensures that any unhandled exception never leaks a raw traceback to the client.


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled exception on %s %s: %s", request.method, request.url, exc)
    return JSONResponse(
        status_code=500,
        content={
            "detail": "An unexpected internal error occurred.",
            "error_code": "INTERNAL_ERROR",
        },
    )


# ── Health check ──────────────────────────────────────────────────────────────


@app.get("/health", tags=["system"], summary="Health check")
async def health_check() -> dict:
    """Returns 200 OK when the service is running."""
    return {"status": "ok", "version": app.version}


# phase:begin phase2_pr1_health_db_route
# Phase 2 PR-1 — database health probe. Returns 200 with a status in
# {"ok","degraded","down"} so a liveness check never crashes the
# service. Phase 1's /health route is unchanged.
@app.get("/api/health/db", tags=["system"], summary="Database health check")
async def health_check_db() -> dict:
    """Probe the Phase 2 engine with ``SELECT 1``.

    The route NEVER raises: ``check_database_health`` catches every
    exception and reports it as ``status="down"`` with the error class
    name as ``reason``.
    """
    return await check_database_health()
# phase:end phase2_pr1_health_db_route
