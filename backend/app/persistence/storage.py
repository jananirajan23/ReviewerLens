"""Report files on local disk (design §4.7.1, §6.1).

    <root>/_staging/          uploads in progress
    <root>/<yyyy>/<mm>/       final storage
    <root>/_pending_writes/   results awaiting a confirmed database commit
    <root>/_orphan_files/     quarantine for files without a submission
"""
from __future__ import annotations

import hashlib
import os
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO

import fitz

from app.auth.settings import platform_settings

STAGING, PENDING, QUARANTINE, ORPHANS = (
    "_staging", "_pending_writes", "_pending_writes/_quarantine", "_orphan_files",
)
_CHUNK = 1024 * 1024


class UploadRejected(Exception):
    def __init__(self, error_code: str, detail: str, status: int = 400) -> None:
        super().__init__(detail)
        self.error_code, self.detail, self.status = error_code, detail, status


@dataclass(frozen=True)
class StagedFile:
    key: str
    sha256: str
    size: int


def root() -> Path:
    return Path(os.path.realpath(platform_settings.report_storage_root))


def resolve(relative: str) -> Path:
    """Absolute path of a storage key, refusing anything outside the root."""
    base = root()
    path = Path(os.path.realpath(base / relative))
    if path == base or not path.is_relative_to(base):
        raise ValueError(f"storage key escapes the storage root: {relative!r}")
    return path


def prepare() -> None:
    """Create the subtrees and check that renames between them are atomic."""
    base = root()
    for name in (STAGING, PENDING, QUARANTINE, ORPHANS):
        (base / name).mkdir(parents=True, exist_ok=True)
    devices = {os.stat(base / name).st_dev for name in (".", STAGING, PENDING, ORPHANS)}
    if len(devices) != 1:
        raise RuntimeError(f"REPORT_STORAGE_ROOT must be on a single filesystem: {base}")


def fsync_dir(path: Path) -> None:
    if os.name == "nt":  # Windows cannot fsync a directory handle
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def replace(source: Path, target: Path) -> None:
    """Atomic rename, retried briefly: on Windows a virus scanner can hold a
    freshly written file open for a moment."""
    for attempt in range(5):
        try:
            os.replace(source, target)
            break
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.1 * 2**attempt)
    fsync_dir(target.parent)


def staging_path(key: str) -> Path:
    return resolve(f"{STAGING}/{key}.pdf")


def object_key(submission_id: uuid.UUID) -> str:
    now = datetime.now(timezone.utc)
    return f"{now:%Y}/{now:%m}/{submission_id}.pdf"


def stage_upload(source: BinaryIO, max_bytes: int) -> StagedFile:
    """Copy an upload into staging, hashing as it streams, and check that it
    is a readable PDF. Blocking: call through ``asyncio.to_thread``."""
    key = str(uuid.uuid4())
    path = staging_path(key)
    digest, size = hashlib.sha256(), 0
    try:
        with open(path, "xb") as target:
            while chunk := source.read(_CHUNK):
                size += len(chunk)
                if size > max_bytes:
                    raise UploadRejected(
                        "FILE_TOO_LARGE",
                        f"The file exceeds the {max_bytes // (1024 * 1024)} MB limit.", 413,
                    )
                digest.update(chunk)
                target.write(chunk)
            target.flush()
            os.fsync(target.fileno())
        fsync_dir(path.parent)
        _check_pdf(path, size)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return StagedFile(key, digest.hexdigest(), size)


def _check_pdf(path: Path, size: int) -> None:
    if size == 0:
        raise UploadRejected("EMPTY_PDF", "The file is empty.")
    with open(path, "rb") as handle:
        if b"%PDF-" not in handle.read(1024):
            raise UploadRejected("INVALID_PDF", "The file is not a valid PDF.")
    try:
        with fitz.open(path, filetype="pdf") as document:
            encrypted, pages = document.needs_pass, document.page_count
    except Exception as exc:
        raise UploadRejected("INVALID_PDF", "The PDF is damaged and cannot be opened.") from exc
    if encrypted:
        raise UploadRejected("INVALID_PDF", "The PDF is password-protected.")
    if pages == 0:
        raise UploadRejected("INVALID_PDF", "The PDF has no pages.")


def discard_staged(key: str) -> None:
    staging_path(key).unlink(missing_ok=True)


def finalise(staging_key: str, storage_key: str) -> None:
    target = resolve(storage_key)
    target.parent.mkdir(parents=True, exist_ok=True)
    replace(staging_path(staging_key), target)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()
