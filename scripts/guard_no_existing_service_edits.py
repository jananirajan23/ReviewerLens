"""Verify that existing protected files have not been modified AND that no
unexpected file has appeared under a protected directory.

NOTE on terminology: everything in this script is based on SHA-256 digests of
files on disk. The file scripts/_protected/baseline.sig holds a SELF-GENERATED
hash of the manifest files — it is NOT a cryptographic signature (there is no
private key involved) and the guard is NOT a merge gate by itself. An
attacker who can commit arbitrary changes to the repository can also
regenerate the baseline hash. Protection against that kind of change relies
on code review and on the CI workflow at
.github/workflows/phase1a_guard.yml running the committed guard.

Checks (git-independent, reads only files on disk):

  (A) BASELINE_TAMPERED
      scripts/_protected/baseline.sig must match the SHA-256 of the seven
      manifest files concatenated in a fixed order:
          paths_full.txt
          paths_aad.txt
          protected_files.sha256
          aad_regions.json
          forbidden_globs.txt
          approved_new_files.txt
          scan_excludes.txt

  (B) PROTECTED_FILE_CHANGED
      Every file in paths_full.txt hashes to the value in
      protected_files.sha256.

  (C) AAD_FILE_CHANGED_OUTSIDE_ALLOWED_REGION
      Every AAD file hashes to its baseline_sha256 after allowed_regions are
      stripped. For Phase 0 all AAD files have allowed_regions = [], so the
      check is a full-file hash match.

  (D) UNEXPECTED_FILE_IN_PROTECTED_DIR  (new in Phase 1A)
      Any file on disk that matches a pattern in forbidden_globs.txt must be
      covered by paths_full.txt, paths_aad.txt, or approved_new_files.txt.
      scan_excludes.txt lists patterns to skip (venvs, caches, build output).

Exit codes:
  0  all checks passed
  1  one or more checks failed (details printed to stderr)
  2  missing manifest files or configuration error

Usage:
  python scripts/guard_no_existing_service_edits.py
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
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

# Order matters for the baseline hash. Changing the order or the set of files
# listed here means every existing baseline.sig becomes BASELINE_TAMPERED
# until a rebaseline is run. That is the intended behaviour.
SIG_INPUT_FILES = [
    PATHS_FULL_FILE,
    PATHS_AAD_FILE,
    BASELINE_FILE,
    AAD_REGIONS_FILE,
    FORBIDDEN_GLOBS_FILE,
    APPROVED_NEW_FILES_FILE,
    SCAN_EXCLUDES_FILE,
]


def sha256_of_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_of_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_baseline(text: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.rstrip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            raise ValueError(f"malformed baseline line {lineno}: {raw!r}")
        digest, path = parts
        result[path] = digest
    return result


def strip_region(text: str, region: dict) -> str:
    begin = region["begin_marker"]
    end = region["end_marker"]
    if text.count(begin) != 1 or text.count(end) != 1:
        raise ValueError(
            f"region {region.get('name', '?')!r}: begin/end marker is not unique"
        )
    start_idx = text.index(begin)
    end_idx = text.index(end, start_idx) + len(end)
    return text[:start_idx] + text[end_idx:]


def read_pattern_list(list_file: Path) -> list[str]:
    patterns: list[str] = []
    for line in list_file.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        patterns.append(stripped)
    return patterns


def _match_any(path: str, patterns: list[str]) -> bool:
    # fnmatch doesn't understand `**` across multiple separators natively,
    # so pre-expand `**/` and `/**` by using Path.match semantics via
    # fnmatch on normalized forward-slash paths. Our patterns use `**` for
    # "any depth"; emulate it by replacing `**` with `*` and also matching
    # against each prefix of the path.
    norm = path.replace(os.sep, "/")
    for pat in patterns:
        if _glob_match(norm, pat):
            return True
    return False


def _glob_match(path: str, pattern: str) -> bool:
    # fnmatch's '*' already crosses nothing; '**' works if we translate it
    # to a regex-friendly form. Keep this dependency-free by expanding '**'
    # into '*' plus a prefix-walk fallback.
    #
    # Fast path: exact fnmatch with '**' → '*' per segment.
    if "**" not in pattern:
        return fnmatch.fnmatchcase(path, pattern)
    # Split by '/' and match segment-by-segment, where '**' consumes zero or
    # more segments.
    pat_parts = pattern.split("/")
    path_parts = path.split("/")
    return _segment_match(path_parts, pat_parts, 0, 0)


def _segment_match(
    path_parts: list[str], pat_parts: list[str], pi: int, ti: int
) -> bool:
    while pi < len(pat_parts):
        p = pat_parts[pi]
        if p == "**":
            if pi == len(pat_parts) - 1:
                return True
            for k in range(ti, len(path_parts) + 1):
                if _segment_match(path_parts, pat_parts, pi + 1, k):
                    return True
            return False
        if ti >= len(path_parts):
            return False
        if not fnmatch.fnmatchcase(path_parts[ti], p):
            return False
        pi += 1
        ti += 1
    return ti == len(path_parts)


def scan_for_new_files(
    forbidden_patterns: list[str],
    approved_paths: set[str],
    covered_paths: set[str],
    exclude_patterns: list[str],
) -> list[str]:
    """Return every file path that matches a forbidden pattern but is not
    listed in paths_full / paths_aad / approved_new_files, and is not under a
    scan-exclude pattern."""
    violations: list[str] = []
    for root, dirs, files in os.walk(REPO_ROOT):
        rel_root = Path(root).relative_to(REPO_ROOT).as_posix()
        # Prune excluded dirs for speed. For "x/**" style patterns we need to
        # detect that this directory itself is under an exclude; os.walk gives
        # us that opportunity.
        dirs[:] = [
            d for d in dirs
            if not _match_any(
                f"{rel_root}/{d}/" if rel_root != "." else f"{d}/",
                exclude_patterns,
            )
        ]
        for name in files:
            rel = (
                f"{rel_root}/{name}" if rel_root != "." else name
            )
            if _match_any(rel, exclude_patterns):
                continue
            if _match_any(rel, forbidden_patterns):
                if rel in covered_paths or rel in approved_paths:
                    continue
                violations.append(rel)
    violations.sort()
    return violations


def main() -> int:
    required = SIG_INPUT_FILES + [BASELINE_SIG_FILE]
    for f in required:
        if not f.exists():
            print(f"ERROR: missing {f}", file=sys.stderr)
            return 2

    # (A) Manifest integrity (chained hash, NOT a cryptographic signature)
    sig_input = b"".join(f.read_bytes() for f in SIG_INPUT_FILES)
    expected_sig = sha256_of_bytes(sig_input)
    actual_sig = BASELINE_SIG_FILE.read_text(encoding="utf-8").strip()
    if expected_sig != actual_sig:
        print(
            "BASELINE_TAMPERED: scripts/_protected/baseline.sig does not match the "
            "SHA-256 of the seven manifest files. Reject this change: a rebaseline "
            "PR must update baseline.sig to the new expected value. Note: this is "
            "a self-generated hash, NOT a cryptographic signature; code review on "
            "the rebaseline PR is the real backstop.",
            file=sys.stderr,
        )
        print(f"  expected: {expected_sig}", file=sys.stderr)
        print(f"  found:    {actual_sig}", file=sys.stderr)
        return 1

    failures: list[str] = []

    # (B) Full-protection paths
    baseline = parse_baseline(BASELINE_FILE.read_text(encoding="utf-8"))
    for path, expected_hash in baseline.items():
        abs_path = REPO_ROOT / path
        if not abs_path.exists():
            failures.append(f"PROTECTED_FILE_CHANGED: {path} (file is missing)")
            continue
        actual = sha256_of_file(abs_path)
        if actual != expected_hash:
            failures.append(
                f"PROTECTED_FILE_CHANGED: {path}\n"
                f"    expected {expected_hash}\n"
                f"    found    {actual}"
            )

    # (C) AAD paths
    aad_data = json.loads(AAD_REGIONS_FILE.read_text(encoding="utf-8"))
    aad_files: dict[str, dict] = aad_data.get("files", {})
    for path, entry in aad_files.items():
        abs_path = REPO_ROOT / path
        if not abs_path.exists():
            failures.append(f"AAD_FILE_CHANGED_OUTSIDE_ALLOWED_REGION: {path} (missing)")
            continue
        text = abs_path.read_text(encoding="utf-8")
        try:
            for region in entry.get("allowed_regions", []) or []:
                text = strip_region(text, region)
        except ValueError as exc:
            failures.append(f"AAD_FILE_CHANGED_OUTSIDE_ALLOWED_REGION: {path}: {exc}")
            continue
        stripped_hash = sha256_of_bytes(text.encode("utf-8"))
        if stripped_hash != entry["baseline_sha256"]:
            failures.append(
                f"AAD_FILE_CHANGED_OUTSIDE_ALLOWED_REGION: {path}\n"
                f"    expected (stripped) {entry['baseline_sha256']}\n"
                f"    found    (stripped) {stripped_hash}"
            )

    # (D) New-file detection
    forbidden_patterns = read_pattern_list(FORBIDDEN_GLOBS_FILE)
    approved_paths = set(read_pattern_list(APPROVED_NEW_FILES_FILE))
    exclude_patterns = read_pattern_list(SCAN_EXCLUDES_FILE)
    covered_paths = set(baseline.keys()) | set(aad_files.keys())
    unexpected = scan_for_new_files(
        forbidden_patterns=forbidden_patterns,
        approved_paths=approved_paths,
        covered_paths=covered_paths,
        exclude_patterns=exclude_patterns,
    )
    for path in unexpected:
        failures.append(
            f"UNEXPECTED_FILE_IN_PROTECTED_DIR: {path}\n"
            f"    This file matches a pattern in forbidden_globs.txt but is not\n"
            f"    listed in paths_full.txt, paths_aad.txt, or approved_new_files.txt."
        )

    if failures:
        print("Guard failed:", file=sys.stderr)
        for line in failures:
            print(f"  {line}", file=sys.stderr)
        return 1

    print(
        f"Guard OK: {len(baseline)} fully-protected + {len(aad_files)} AAD + "
        f"{len(approved_paths)} approved-additive files; "
        f"no unexpected files under forbidden globs."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
