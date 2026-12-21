"""Behavioural tests for scripts/guard_no_existing_service_edits.py new-file
detection (introduced in Phase 1A).

Every test:
  * Creates a temporary file somewhere in the working tree.
  * Runs the guard as a subprocess (so it reads real manifest files).
  * Asserts the expected return code and error code.
  * Cleans up the temporary file in a `finally` block.

If a test fails after the create step but before cleanup, the follow-up tests
(and `scripts/guard_no_existing_service_edits.py`) will reliably report
UNEXPECTED_FILE_IN_PROTECTED_DIR until the file is removed. That is
intentional — residue from a failed run should fail the guard, not slip past
it silently.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
GUARD = REPO_ROOT / "scripts" / "guard_no_existing_service_edits.py"


def run_guard() -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(GUARD)],
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT),
    )


def test_guard_clean_on_pristine_tree():
    r = run_guard()
    assert r.returncode == 0, (
        f"Guard unexpectedly failed on the pristine tree: {r.stderr!r}"
    )
    assert "no unexpected files" in r.stdout


def test_new_service_file_detected_as_unexpected():
    sneaky = REPO_ROOT / "backend" / "app" / "services" / "sneaky_phase1a.py"
    assert not sneaky.exists(), "pre-condition: file must not exist"
    sneaky.write_text("# phase1a probe\n", encoding="utf-8")
    try:
        r = run_guard()
        assert r.returncode == 1, (
            f"Guard should have failed but returned {r.returncode}; stderr={r.stderr!r}"
        )
        assert "UNEXPECTED_FILE_IN_PROTECTED_DIR" in r.stderr
        assert "backend/app/services/sneaky_phase1a.py" in r.stderr
    finally:
        if sneaky.exists():
            sneaky.unlink()


def test_new_agent_file_detected_as_unexpected():
    sneaky = REPO_ROOT / "backend" / "app" / "agents" / "sneaky_phase1a.py"
    assert not sneaky.exists()
    sneaky.write_text("# phase1a probe\n", encoding="utf-8")
    try:
        r = run_guard()
        assert r.returncode == 1
        assert "UNEXPECTED_FILE_IN_PROTECTED_DIR" in r.stderr
        assert "backend/app/agents/sneaky_phase1a.py" in r.stderr
    finally:
        if sneaky.exists():
            sneaky.unlink()


def test_new_test_file_in_tests_detected_as_unexpected():
    sneaky = REPO_ROOT / "backend" / "tests" / "test_sneaky_phase1a.py"
    assert not sneaky.exists()
    sneaky.write_text("def test_nothing(): pass\n", encoding="utf-8")
    try:
        r = run_guard()
        assert r.returncode == 1
        assert "UNEXPECTED_FILE_IN_PROTECTED_DIR" in r.stderr
        assert "backend/tests/test_sneaky_phase1a.py" in r.stderr
    finally:
        if sneaky.exists():
            sneaky.unlink()


def test_approved_new_file_accepted():
    # Pick an approved_new_files entry that is NOT a snapshot JSON (so we
    # don't fight a real snapshot). The guard self-tests file itself is
    # approved; adding then removing an approved file should flip the guard
    # from "missing is fine" to "present is fine".
    #
    # We instead exercise the "approved file is present and fine" path by
    # creating a file whose path IS in approved_new_files.txt but that is
    # otherwise brand new to the tree. The only safe candidate is the
    # agent2 mocked snapshot JSON/py that Phase 1A will add. Use a path in
    # approved_new_files but under a /tmp-ish nested name so it doesn't
    # collide with anything real.
    approved_list = (REPO_ROOT / "scripts" / "_protected" / "approved_new_files.txt").read_text(encoding="utf-8")
    assert "backend/tests/snapshots/test_regression_literature_mocked.py" in approved_list, (
        "sanity: approved_new_files must contain the literature snapshot test"
    )
    # If the approved file already exists, the guard already says OK (we rely
    # on test_guard_clean_on_pristine_tree). If it doesn't exist yet, create
    # a stub; the guard must still say OK because the file is approved.
    target = REPO_ROOT / "backend" / "tests" / "snapshots" / "test_regression_literature_mocked.py"
    pre_exists = target.exists()
    if not pre_exists:
        target.write_text("# approved stub\n", encoding="utf-8")
    try:
        r = run_guard()
        assert r.returncode == 0, (
            f"Guard should accept an approved file; stderr={r.stderr!r}"
        )
    finally:
        if not pre_exists and target.exists():
            target.unlink()


def test_excluded_dir_not_flagged():
    # Files inside a scan-excluded directory (e.g. a venv) must never be
    # flagged, even when their name matches a forbidden pattern.
    venv_like = REPO_ROOT / ".venv312" / "Lib" / "site-packages" / "fake_app" / "api" / "sneaky.py"
    created_root = False
    if not venv_like.parent.exists():
        venv_like.parent.mkdir(parents=True, exist_ok=True)
        created_root = True
    venv_like.write_text("# inside excluded venv dir\n", encoding="utf-8")
    try:
        r = run_guard()
        assert r.returncode == 0, (
            f"Guard should ignore files under .venv312/; stderr={r.stderr!r}"
        )
    finally:
        if venv_like.exists():
            venv_like.unlink()
        if created_root:
            # Best-effort cleanup of the directories we created.
            parent = venv_like.parent
            while parent != REPO_ROOT / ".venv312" / "Lib" / "site-packages":
                try:
                    parent.rmdir()
                except OSError:
                    break
                parent = parent.parent


def test_excluded_pycache_not_flagged():
    cache_dir = REPO_ROOT / "backend" / "app" / "services" / "__pycache__"
    cache_file = cache_dir / "sneaky.py"
    created = False
    if not cache_dir.exists():
        cache_dir.mkdir(parents=True, exist_ok=True)
        created = True
    cache_file.write_text("# inside pycache\n", encoding="utf-8")
    try:
        r = run_guard()
        assert r.returncode == 0, (
            f"Guard should ignore __pycache__; stderr={r.stderr!r}"
        )
    finally:
        if cache_file.exists():
            cache_file.unlink()
        if created and cache_dir.exists():
            try:
                cache_dir.rmdir()
            except OSError:
                pass
