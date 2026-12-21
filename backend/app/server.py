"""ReviewerLens platform server.

    uvicorn app.server:app --port 8000        (from backend/)

Combines the Phase 1 API (app.main, unchanged and still runnable on its own)
with accounts, projects, persistent reviews and faculty workflows. Requires
PostgreSQL: set DATABASE_URL and AUTH_JWT_SECRET (see .env.example).
"""
from __future__ import annotations

import asyncio
import logging
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, TimeoutError as PoolTimeoutError

import app.ocr_path  # noqa: F401  (before the modules that read TESSERACT_CMD)
from app import main as phase1
from app.auth.settings import platform_settings
from app.core.config import settings
from app.db.config import load_database_settings
from app.db.engine import get_engine
from app.db.lifespan import shutdown_database, startup_database
from app.persistence import reconciler, storage
from app.persistence.worker import ReviewWorker
from app.portal import accounts, projects, reviews
from app.review.concurrency import begin_shutdown
from app.review.orchestrator import drain_active_reviews

logger = logging.getLogger(__name__)

BACKEND = Path(__file__).resolve().parent.parent
FRONTEND = BACKEND.parent / "frontend" / "portal" / "dist"


async def _check_schema() -> None:
    """Upgrade the schema in development; refuse to start on a mismatch in production."""
    head = ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini"))).get_current_head()
    async with get_engine().connect() as conn:
        exists = await conn.scalar(text("SELECT to_regclass('alembic_version')"))
        current = await conn.scalar(text("SELECT version_num FROM alembic_version")) if exists else None
    if current == head:
        return
    if platform_settings.is_production:
        raise RuntimeError(f"Database schema is at {current}, expected {head}. Run: alembic upgrade head")
    logger.info("Upgrading the database schema from %s to %s.", current, head)
    # A separate process: Alembic's env.py runs its own event loop and engine.
    await asyncio.to_thread(
        subprocess.run, [sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, check=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    platform_settings.validate_for_startup()
    if not load_database_settings().url.startswith("postgresql+asyncpg://"):
        raise RuntimeError("DATABASE_URL must be a postgresql+asyncpg:// URL.")
    storage.prepare()
    await startup_database()
    sweeper = None
    app.state.worker = worker = ReviewWorker()
    try:
        await _check_schema()
        await reconciler.check_files()
        await reconciler.tick(worker)
        sweeper = asyncio.create_task(reconciler.loop(worker), name="reconciler")
        worker.start()
        yield
    finally:
        # Order matters (design §11.2): stop taking work, let running reviews
        # finish and store their results, and only then close the database.
        begin_shutdown()
        await worker.stop_dispatcher()
        await drain_active_reviews()
        await worker.drain(settings.review_shutdown_timeout_sec)
        if sweeper is not None:
            sweeper.cancel()
            await asyncio.gather(sweeper, return_exceptions=True)
        await shutdown_database()


app = FastAPI(
    title="ReviewerLens", version="1.0.0", lifespan=lifespan,
    description="AI-assisted project-report review: R0 → R1 → R2 → FINAL.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.app_env == "development" else [],
    allow_credentials=False, allow_methods=["*"], allow_headers=["*"],
)

if platform_settings.standalone_tools_enabled:
    for module in (phase1.documents, phase1.literature, phase1.agent1, phase1.agent2, phase1.reviews):
        app.include_router(module.router, prefix="/api")
app.add_api_route("/health", phase1.health_check, tags=["system"])
app.add_api_route("/api/health/db", phase1.health_check_db, tags=["system"])
for router in (accounts.auth_router, accounts.admin_router, projects.router, reviews.router):
    app.include_router(router, prefix="/api")

app.add_exception_handler(Exception, phase1.unhandled_exception_handler)


async def _database_error(request: Request, exc: Exception) -> JSONResponse:
    if isinstance(exc, DBAPIError) and not exc.connection_invalidated and not isinstance(
            exc.orig, (OSError, ConnectionError)):
        return await phase1.unhandled_exception_handler(request, exc)
    logger.error("Database unavailable on %s %s: %s", request.method, request.url.path, type(exc).__name__)
    return JSONResponse(status_code=503, content={"detail": {
        "detail": "The database is not available. Try again shortly.",
        "error_code": "DATABASE_UNAVAILABLE"}})


for error in (DBAPIError, PoolTimeoutError, ConnectionError):
    app.add_exception_handler(error, _database_error)


# The built frontend, when present, is served from the same origin.
if (FRONTEND / "index.html").is_file():

    @app.get("/{path:path}", include_in_schema=False)
    async def frontend(path: str):
        if path == "api" or path.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": "Not Found"})
        target = (FRONTEND / path).resolve()
        if path and target.is_relative_to(FRONTEND.resolve()) and target.is_file():
            return FileResponse(target)
        return FileResponse(FRONTEND / "index.html", headers={"Cache-Control": "no-cache"})
