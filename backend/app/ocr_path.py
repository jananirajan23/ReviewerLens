"""Find Tesseract wherever its installer put it.

The Phase 1 modules read TESSERACT_CMD from the environment when they are
imported and otherwise expect C:\\Program Files. An installation without
administrator rights goes to the user's own folder, so import this first.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from dotenv import dotenv_values


def _candidates():
    yield os.environ.get("TESSERACT_CMD")
    yield dotenv_values(Path(__file__).resolve().parent.parent / ".env").get("TESSERACT_CMD")
    yield shutil.which("tesseract")
    for base in ("ProgramFiles", "LOCALAPPDATA"):
        if folder := os.environ.get(base):
            yield str(Path(folder, "Programs" if base == "LOCALAPPDATA" else "", "Tesseract-OCR", "tesseract.exe"))


def configure() -> str | None:
    """Export the first Tesseract that exists, for this process and its children."""
    for path in _candidates():
        if path and Path(path).is_file():
            os.environ["TESSERACT_CMD"] = path
            if not shutil.which("tesseract"):
                os.environ["PATH"] = str(Path(path).parent) + os.pathsep + os.environ.get("PATH", "")
            return path
    return None


configure()
