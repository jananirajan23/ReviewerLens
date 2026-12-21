"""Compute (or recompute) the protected-file hash baseline.

Reads scripts/_protected/paths_full.txt and scripts/_protected/paths_aad.txt,
hashes each listed file, and writes:
  - scripts/_protected/protected_files.sha256  (<sha256> <relpath>\\n ...)
  - scripts/_protected/aad_regions.json        (baseline hash per AAD file; the
                                                allowed_regions list is kept
                                                empty by this script and only
                                                extended in a dedicated
                                                "rebaseline" PR; see README.md)
  - scripts/_protected/baseline.sig            (SHA-256 of the seven manifest
                                                files concatenated in a fixed
                                                order; the guard verifies this
                                                before trusting the baseline.
                                                This is a SELF-GENERATED HASH,
                                                NOT a cryptographic signature.)

Phase 1A additions: the hash input ALSO covers forbidden_globs.txt,
approved_new_files.txt and scan_excludes.txt, so any change to the new-file
scan policy is detected too.

This script is git-independent. It only reads/writes files on disk.

Usage (from repository root):
    python scripts/compute_protected_baseline.py
    python scripts/compute_protected_baseline.py --dry-run

The script refuses to overwrite an existing baseline unless --force is passed.
That protects against an accidental re-baseline. See scripts/_protected/README.md
for the change-control policy.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PROTECTED_DIR = REPO_ROOT / "scripts" / "_protected"

PATHS_FULL_FILE = PROTECTED_DIR / "paths_full.txt"
PATHS_AAD_FILE = PROTECTED_DIR / "paths_aad.txt"
BASELINE_FILE = PROTECTED_DIR / "protected_files.sha256"
AAD_REGIONS_FILE = PROTECTED_DIR / "aad_regions.json"
BASELINE_SIG_FILE = PROTECTED_DIR / "baseline.sig"

# Phase 1A additions
FORBIDDEN_GLOBS_FILE = PROTECTED_DIR / "forbidden_globs.txt"
APPROVED_NEW_FILES_FILE = PROTECTED_DIR / "approved_new_files.txt"
SCAN_EXCLUDES_FILE = PROTECTED_DIR / "scan_excludes.txt"


def read_path_list(list_file: Path) -> list[str]:
    paths: list[str] = []
    for line in list_file.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        paths.append(stripped)
    return paths


def sha256_of_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_of_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_text(path: Path, text: str, dry_run: bool) -> None:
    if dry_run:
        print(f"[dry-run] would write {path} ({len(text)} chars)")
        return
    path.write_text(text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow overwriting an existing baseline.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report what would be written; change nothing.",
    )
    args = parser.parse_args()

    for required in (PATHS_FULL_FILE, PATHS_AAD_FILE,
                      FORBIDDEN_GLOBS_FILE, APPROVED_NEW_FILES_FILE,
                      SCAN_EXCLUDES_FILE):
        if not required.exists():
            print(f"ERROR: missing {required}", file=sys.stderr)
            return 2

    if not args.dry_run and not args.force:
        if BASELINE_FILE.exists() or BASELINE_SIG_FILE.exists():
            print(
                "ERROR: a baseline already exists. Pass --force to re-baseline "
                "AFTER a named reviewer has approved it. See "
                "scripts/_protected/README.md for the policy.",
                file=sys.stderr,
            )
            return 2

    full_paths = read_path_list(PATHS_FULL_FILE)
    aad_paths = read_path_list(PATHS_AAD_FILE)

    missing = [p for p in full_paths + aad_paths if not (REPO_ROOT / p).is_file()]
    if missing:
        print("ERROR: these paths are listed but do not exist:", file=sys.stderr)
        for p in missing:
            print(f"  {p}", file=sys.stderr)
        return 2

    overlap = set(full_paths) & set(aad_paths)
    if overlap:
        print(
            "ERROR: these paths appear in BOTH paths_full.txt and paths_aad.txt:",
            file=sys.stderr,
        )
        for p in sorted(overlap):
            print(f"  {p}", file=sys.stderr)
        return 2

    full_lines = []
    for p in sorted(full_paths):
        h = sha256_of_file(REPO_ROOT / p)
        full_lines.append(f"{h}  {p}")
    baseline_text = "\n".join(full_lines) + "\n"
    write_text(BASELINE_FILE, baseline_text, args.dry_run)

    aad_entries = {}
    for p in sorted(aad_paths):
        h = sha256_of_file(REPO_ROOT / p)
        aad_entries[p] = {
            "baseline_sha256": h,
            "allowed_regions": [],
        }
    aad_text = json.dumps(
        {"generator_version": 1, "files": aad_entries},
        indent=2,
        sort_keys=True,
        ensure_ascii=False,
    ) + "\n"
    write_text(AAD_REGIONS_FILE, aad_text, args.dry_run)

    # Order MUST match guard_no_existing_service_edits.py SIG_INPUT_FILES.
    sig_input = (
        PATHS_FULL_FILE.read_bytes()
        + PATHS_AAD_FILE.read_bytes()
        + (baseline_text.encode("utf-8") if args.dry_run else BASELINE_FILE.read_bytes())
        + (aad_text.encode("utf-8") if args.dry_run else AAD_REGIONS_FILE.read_bytes())
        + FORBIDDEN_GLOBS_FILE.read_bytes()
        + APPROVED_NEW_FILES_FILE.read_bytes()
        + SCAN_EXCLUDES_FILE.read_bytes()
    )
    sig = sha256_of_bytes(sig_input)
    write_text(BASELINE_SIG_FILE, sig + "\n", args.dry_run)

    print(f"Protected files hashed:  {len(full_paths)}")
    print(f"AAD files hashed:        {len(aad_paths)}")
    print(f"baseline.sig:            {sig}")
    if args.dry_run:
        print("Dry run: no files written.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
