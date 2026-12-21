"""Start ReviewerLens: database, web pages and API on http://127.0.0.1:8000.

    python scripts/run_app.py           start everything
    python scripts/run_app.py --demo    also create the demo accounts

Run it with the Python environment that has backend/requirements.txt
installed. Press Ctrl+C to stop the server; the local database keeps running
until ``python scripts/dev_db.py stop``.
"""
from __future__ import annotations

import subprocess
import sys

import dev_db

ROOT = dev_db.ROOT
BACKEND, FRONTEND = ROOT / "backend", ROOT / "frontend"


def frontend_is_stale() -> bool:
    built = FRONTEND / "portal" / "dist" / "index.html"
    if not built.exists():
        return True
    sources = [*(FRONTEND / "portal" / "src").rglob("*.*"), FRONTEND / "portal" / "index.html"]
    return max(p.stat().st_mtime for p in sources) > built.stat().st_mtime


def main() -> None:
    if (dev_db.DATA_DIR / "PG_VERSION").exists():
        dev_db.start()
    elif not dev_db._env_values().get("DATABASE_URL"):
        dev_db.init()
    npm = dev_db.shutil.which("npm")
    if frontend_is_stale():
        if not npm:
            sys.exit("Node.js (npm) is needed to build the web pages.")
        if not (FRONTEND / "node_modules").exists():
            subprocess.run([npm, "ci"], cwd=FRONTEND, check=True)
        subprocess.run([npm, "exec", "vite", "--", "build", "--config", "vite.portal.config.ts"],
                       cwd=FRONTEND, check=True)
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, check=True)
    if "--demo" in sys.argv:
        subprocess.run([sys.executable, "-m", "app.portal.seed_demo"], cwd=BACKEND, check=True)
    print("ReviewerLens: http://127.0.0.1:8000  (Ctrl+C to stop)", flush=True)
    try:
        subprocess.run([sys.executable, "-m", "uvicorn", "app.server:app", "--port", "8000"], cwd=BACKEND)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
