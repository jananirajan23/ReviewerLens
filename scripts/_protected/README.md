# Protected-file manifest

This directory holds the baseline that `scripts/guard_no_existing_service_edits.py`
checks against. It freezes the behaviour of the existing Agent 1 / Agent 2
pipeline during the multi-stage review enhancement.

## Important terminology

`scripts/_protected/baseline.sig` is a **SELF-GENERATED SHA-256 HASH**, not a
cryptographic signature. There is no private key. Anyone who can commit to
the repository can also regenerate the hash. The hash is useful as a **tamper
indicator** that catches silent edits to the baseline files; it is NOT a
merge gate by itself. The real backstops are:

1. The CI workflow `.github/workflows/phase1a_guard.yml` running the
   **committed** guard on every push and pull request (so a locally modified
   guard cannot bypass it).
2. Code review on any PR that touches `scripts/_protected/` (treated as a
   rebaseline PR; see §3 below).

The guard script and this README deliberately use the word "hash", not
"signature", to avoid implying cryptographic authentication the mechanism
does not provide.

## Files

| File | Written by | Role |
|---|---|---|
| `paths_full.txt` | Author (human) | List of fully-protected paths — no byte change allowed. |
| `paths_aad.txt` | Author (human) | List of approved-additive-diff (AAD) paths. |
| `forbidden_globs.txt` | Author (human) | Glob patterns under which no new files may appear without approval. |
| `approved_new_files.txt` | Author (human) | New files explicitly approved to exist under a forbidden pattern. Content is not hash-checked. |
| `scan_excludes.txt` | Author (human) | Directories/patterns the new-file scanner skips (venvs, caches, build output). |
| `aad_regions.json` | `compute_protected_baseline.py` | Baseline hash per AAD file + allowed additive regions (empty for Phase 0, extended by rebaseline PRs). |
| `protected_files.sha256` | `compute_protected_baseline.py` | `<sha256>  <path>` per line, one per fully-protected file. |
| `baseline.sig` | `compute_protected_baseline.py` | SHA-256 of the seven author-and-generated manifest files concatenated in a fixed order. Self-generated hash, NOT a cryptographic signature. |

## Change control

The guard mechanically enforces most of what matters. Two layers — the
decision to rebaseline at all, and running the committed guard on CI — are
not purely mechanical.

1. Any PR that modifies a protected file and does not touch this directory is
   caught by `guard_no_existing_service_edits.py` and must be rejected.
2. Any PR that adds a file matching a pattern in `forbidden_globs.txt`
   without listing it in `paths_full.txt`, `paths_aad.txt` or
   `approved_new_files.txt` fails with `UNEXPECTED_FILE_IN_PROTECTED_DIR`.
3. A PR that intends to introduce a legitimate change to a protected file
   must either:
   - Move the file from `paths_full.txt` to `paths_aad.txt` and add an
     `allowed_regions` entry describing the exact additive region
     (identified by unique `# phase:begin <name>` / `# phase:end <name>`
     markers inside the file); or
   - Be a rebaseline PR: run `python scripts/compute_protected_baseline.py
     --force`, which regenerates `protected_files.sha256`, `aad_regions.json`
     and `baseline.sig` atomically from the current working tree.
4. A rebaseline PR should touch **only** this directory. A planned `baseline_only_pr`
   CI check rejects any PR that modifies both a protected file and the
   baseline directory in a single commit range. Until that check is
   deployed, the control is a documented review policy only.
5. A rebaseline PR is reviewed by a named reviewer listed below. The reviewer
   confirms:
   - The diff is a planned structural change, not an accidental edit.
   - Any new AAD region's markers are unique inside the file.
   - The `baseline.sig` value in the PR matches the output of
     `python scripts/compute_protected_baseline.py --dry-run` on the PR's tree.
6. The guard itself (`scripts/guard_no_existing_service_edits.py`),
   `scripts/compute_protected_baseline.py`, and this README are listed in
   `paths_full.txt`. A change to any of them follows the same rebaseline
   policy. If a rebaseline PR weakens the guard, reject it unless the
   weakening is explicitly justified in the PR description and acknowledged
   by a second named reviewer.

## Named reviewers (Phase 1A)

- Project owner (sole reviewer): **vidhursh1627@gmail.com**

A second reviewer is required for any rebaseline PR before Phase 1B begins.
Until that second reviewer is named, Phase 1B rebaseline operations should
only happen when the owner explicitly asks for one in writing.

## Local vs CI protection — what each catches

| Scenario | Local `python scripts/guard_no_existing_service_edits.py` | CI (Phase 1A workflow) |
|---|---|---|
| Developer edits a protected file and runs the local guard honestly. | Detects. | Detects on push. |
| Developer edits a protected file, forgets to run the guard, pushes. | Not detected locally. | Detects. |
| Developer edits a protected file AND locally replaces the guard with a pass-through stub. | Says OK (stub). | Detects, because the committed guard runs on CI, not the stub. |
| Developer edits a protected file AND the baseline AND the guard, in one PR. | Says OK (rebaselined). | Says OK (rebaselined). Only **code review** catches this as a rebaseline without a second reviewer. |
| Developer adds a brand-new file under a forbidden glob without listing it. | Detects (`UNEXPECTED_FILE_IN_PROTECTED_DIR`). | Detects. |

The last row is the irreducible limitation: a hash-based guard cannot
distinguish a legitimate rebaseline from a malicious one. Code review on
`_protected/` PRs is required.

## Why hashes and not git?

The project is not currently a git repository. The guard uses committed
SHA-256 manifests so it works on any checkout, inside CI or on a developer
machine, regardless of whether git is initialized. When a Git repository is
set up for Phase 1B, CI picks up the committed guard directly; the guard's
own logic does not depend on `git` at any point.

## What the baseline does NOT guarantee

Hashing only protects file **bytes** (plus the presence/absence of new files
under the forbidden globs). It does NOT guarantee:

- the suite's actual pass/fail status (environment, dependency versions, LLM
  endpoint availability, OS libraries); that is the job of the regression
  snapshots in `backend/tests/snapshots/`;
- that transitive behaviour hasn't changed — a new dependency version in a
  venv, or a system-level library update, can change pipeline output
  without any file in the repository changing;
- cryptographic authentication of commits — again, `baseline.sig` is a hash,
  not a signature.
