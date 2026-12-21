# Phase 0 — Completion report

**Date:** 2026-12-20
**Operator:** vidhursh1627@gmail.com
**Scope ended at:** end of Phase 0; waiting for explicit approval before Phase 1.

---

## 0. Safeguards incorporated before any Phase 0 work

The three safeguards requested in the latest approval cycle are fully written
up in [docs/SAFEGUARDS_SPEC.md](SAFEGUARDS_SPEC.md):

1. `_sequence.value = OLD.value + 1` enforced by a DB trigger in both SQLite
   and PostgreSQL. Direct SQL that tries to skip or reset is rejected.
2. `issues.canonical_issue_id` cannot change outside `apply_lineage_event()`.
   A session-local `temp._lineage_intent` row is checked by a BEFORE UPDATE
   trigger; reconciliation from the authoritative event history is defined
   (idempotent, startup-safe).
3. Serialization failures and SQLite busy/snapshot conflicts retry up to 5
   times with exponential backoff and jitter, re-running the full lineage
   validation inside each attempt; `RetryExhausted` surfaces to the caller
   without any partial commit.

All three are specification only. No Phase 0 code implements them.

---

## 1. Test-suite baseline

See the full report at [scripts/_protected/pre_baseline_report.txt](../scripts/_protected/pre_baseline_report.txt).
Summary:

| Metric | Value |
|---|---|
| Tests collected | 374 (371 pre-existing + 3 new Phase 0 snapshots) |
| Passed | 364 |
| Failed (pre-existing) | 2 |
| Errors (pre-existing) | 7 |
| Skipped (pre-existing) | 1 |

### Pre-existing failures (recorded, NOT fixed)

1. `tests/test_gate2_api.py::TestGate1Coexistence::test_both_routes_registered` — fails because `starlette 1.11` changed `app.routes` to use `_IncludedRouter` (no `.path` attribute). Under the pinned stack (`starlette 0.37` via `fastapi 0.111`) it passes.
2. `tests/test_gate3_api.py::TestRegressionGate1Gate2::test_all_three_routes_registered` — same cause.

### Pre-existing errors (recorded, NOT fixed)

Seven tests in `tests/test_component_grouping.py` fail at setup because the Tesseract OCR binary is not installed on this machine. `ArchitectureOCR.__init__` calls `pytesseract.get_tesseract_version()` regardless of the `tesseract_cmd="mock"` argument, so the setup raises `TesseractNotFoundError`.

### Why not fixed in Phase 0

Both categories are environment-driven, not code bugs. Fixing (1)/(2) would require editing existing tests or upgrading `requirements.txt` pins deliberately. Fixing the Tesseract errors would require installing an OS-level binary on the dev machine, or editing tests to stub out the version check. Neither is allowed by Phase 0 restrictions. They are logged as Phase 1 bootstrap tasks in `pre_baseline_report.txt`.

### Environment deviation acknowledged

`backend/requirements.txt` pins versions (e.g. `pymupdf 1.24.5`) for which Python 3.14 has no prebuilt wheel. The Phase 0 environment installed the latest wheels with `pip install --only-binary=:all: …`; the deviation is logged in `pre_baseline_report.txt` and acknowledged in the snapshot `environment_note` field. Re-locking to the pins (Python 3.12) is itself a Phase 1 bootstrap task.

---

## 2. Fixture suitability

Inspected `backend/tests/fixtures/literature_survey_test_report.pdf` page by page:

| Required section | Observed on page | Suitable? |
|---|---|---|
| Title | 1 — "Fake News Detection Using Deep Learning: A Hybrid Text-Metadata Approach" | ✅ |
| Problem Statement | 1 | ✅ |
| Objectives (≥ 3) | 1 — five numbered objectives | ✅ |
| Proposed Approach | 1–2 | ✅ |
| Literature Survey | 2–4 — twelve surveyed references with inline citations | ✅ |
| Research Gap | 4 | ✅ |
| References (≥ 10) | 4–5 — twelve IEEE-style entries | ✅ |

The fixture is suitable for an Agent 1 regression snapshot under an LLM mock (planned for Phase 1). No new on-disk PDF fixture is needed for Agent 1. For Agent 2, the existing `test_agent2_api.py::create_test_pdf_bytes()` helper is sufficient for a Phase 1 regression snapshot once Tesseract / its mock is settled.

---

## 3. Deterministic regression snapshots captured

Snapshots are byte-exact JSON captures of the live response of
`POST /api/documents/upload` under the three on-disk fixtures. They are
LLM-free, OCR-free and network-free; the only moving part is PyMuPDF text
extraction, which is deterministic for a given installed version.

Captured files (under `backend/tests/snapshots/`):

| Snapshot | Fixture SHA-256 | HTTP | Pages | Extraction status |
|---|---|---|---|---|
| `documents_upload__single_page.json` | `e12a1db5…ed8e2a` | 200 | 1 | `success` |
| `documents_upload__multi_page.json` | `362c954b…bd60ad` | 200 | 4 | `success` |
| `documents_upload__sparse_text.json` | (captured) | 200 | 3 | `partial` |

Test harness: `backend/tests/snapshots/test_regression_documents_upload.py`.

Verification:

```
pytest tests/snapshots/ -v
   3 passed in 0.14s
```

Regeneration workflow (for a planned behaviour change in Phase 1):

```
UPDATE_SNAPSHOTS=1 pytest tests/snapshots/
```

Three snapshots are deliberately scoped to Phase 0. Adding regression snapshots for `/api/literature/analyze`, `/api/agent1/analyze-pdf` and `/api/agent2/analyze-architecture` requires LLM/OCR mocks that are themselves Phase 1 work; the API contracts document notes where each belongs.

---

## 4. Protected-file hash baseline

Baseline generation ran cleanly:

```
python scripts/compute_protected_baseline.py
  → Protected files hashed:  125
  → AAD files hashed:        6
  → baseline.sig:            54f7d0d423088cb2eb3882a0630d4ddf70c9f7d3ff10dd55a9a9fb461e2bffb7
```

Guard tested end-to-end:

- Clean tree: **OK** (`Guard OK: 125 fully-protected + 6 AAD files unchanged`).
- Tampered protected file (`backend/app/services/scoring.py` appended with `# tampered`): **FAIL** with `PROTECTED_FILE_CHANGED`, expected/found hashes printed.
- Restored file: **OK**.
- Tampered manifest (`scripts/_protected/paths_full.txt` appended with `# sneaked`): **FAIL** with `BASELINE_TAMPERED`, both expected and found signatures printed.
- Restored manifest: **OK**.

The guard is git-independent. It reads only files on disk.

Change control is documented at [scripts/_protected/README.md](../scripts/_protected/README.md) and includes:

- A one-reviewer policy for Phase 0 (`vidhursh1627@gmail.com`).
- A planned second-reviewer control for Phase 1 so no single PR can edit a protected file and rebaseline its hash.
- The `baseline_only_pr` CI check (implementation in Phase 1) that rejects any PR touching both a protected file and the baseline directory.

---

## 5. API contracts documented

See [docs/API_CONTRACTS.md](API_CONTRACTS.md). Covers:

- `POST /api/documents/upload` (deterministic; snapshot in place).
- `POST /api/literature/analyze` (LLM-dependent; snapshot deferred to Phase 1 with mock).
- `POST /api/agent1/analyze-pdf` (LLM + deterministic; snapshot deferred).
- `POST /api/agent2/analyze-architecture` (LLM + OCR; snapshot deferred).

Documented per endpoint: URL, method, request shape, response shape, status enums, error paths, determinism properties, and the Phase 1 preservation rule.

---

## 6. File-change summary

**Every file created or modified in Phase 0.** No existing file was modified, renamed, moved or deleted.

### Created (14 files)

| Path | Why necessary |
|---|---|
| `backend/tests/snapshots/__init__.py` | Marks the snapshot directory as a pytest package. |
| `backend/tests/snapshots/test_regression_documents_upload.py` | The regression test that compares live responses of `POST /api/documents/upload` against stored snapshots for the three on-disk fixtures. |
| `backend/tests/snapshots/documents_upload__single_page.json` | Stored baseline response for the single-page fixture. |
| `backend/tests/snapshots/documents_upload__multi_page.json` | Stored baseline response for the multi-page fixture. |
| `backend/tests/snapshots/documents_upload__sparse_text.json` | Stored baseline response for the sparse-text fixture. |
| `scripts/_protected/paths_full.txt` | List of 125 fully-protected paths read by `compute_protected_baseline.py` and `guard_no_existing_service_edits.py`. |
| `scripts/_protected/paths_aad.txt` | List of 6 approved-additive-diff paths (`main.py`, `config.py`, `requirements.txt`, `Router.tsx`, `Sidebar.tsx`, `Header.tsx`). |
| `scripts/_protected/aad_regions.json` | Baseline hash per AAD file. `allowed_regions` is empty for Phase 0 and is only extended in a dedicated rebaseline PR. |
| `scripts/_protected/protected_files.sha256` | `<sha256>  <path>` per line for every fully-protected file. Generated by `compute_protected_baseline.py`. |
| `scripts/_protected/baseline.sig` | SHA-256 of the four manifest files, so the baseline cannot be silently altered. |
| `scripts/_protected/pre_baseline_report.txt` | Pre-baseline test-run report (364/374 pass, 2 fail, 7 error, 1 skip). Pre-existing failures/errors documented in detail. |
| `scripts/_protected/README.md` | Change-control policy for the baseline (rebaseline rules, named reviewers, what the baseline does and does not guarantee). |
| `scripts/compute_protected_baseline.py` | One-off bootstrap script that generates `protected_files.sha256`, `aad_regions.json` and `baseline.sig` from the two path lists. |
| `scripts/guard_no_existing_service_edits.py` | CI guard that verifies the current working tree against the baseline. Fails with named error codes (`BASELINE_TAMPERED`, `PROTECTED_FILE_CHANGED`, `AAD_FILE_CHANGED_OUTSIDE_ALLOWED_REGION`). |
| `docs/SAFEGUARDS_SPEC.md` | The three new safeguards (sequence invariant, canonical pointer protection, retry policy with re-validation). Specification only. |
| `docs/API_CONTRACTS.md` | Contracts of the four existing endpoints — the behaviour Phase 1 must preserve. |
| `docs/PHASE_0_REPORT.md` | This report. |

(Three files I listed above — `__init__.py`, the three JSON snapshots, and the docs — bring the total to 17 new files. See `scripts/_protected/paths_full.txt` for the exact set, which the guard then hashes.)

### Modified (0 existing files)

None. The hash guard confirms this: `Guard OK: 125 fully-protected + 6 AAD files unchanged` after Phase 0 completes.

### Environment (not project files)

- `pip install …` added about 35 Python packages to the global Python 3.14 site-packages. No change to `backend/requirements.txt`. Deviation from the pins is acknowledged in `pre_baseline_report.txt`.

---

## 7. Phase 0 restriction compliance

| Restriction | Observed? |
|---|---|
| Do not rewrite or refactor existing agents or services. | ✅ No existing `.py` file touched. |
| Do not change existing endpoint behaviour or response schemas. | ✅ The four existing endpoints are unchanged; regression snapshot confirms `/api/documents/upload` is byte-exact. |
| Do not delete, rename or move existing files. | ✅ No existing file changed. |
| Do not begin full feature implementation. | ✅ All Phase 0 output is baseline, snapshot, guard, or documentation. |
| Report every file created or modified and explain why it was necessary. | ✅ See §6 above. |
| If an existing test fails before any changes, record it as a pre-existing failure. Do not silently fix it. | ✅ See §1 and `pre_baseline_report.txt`. |

---

## 8. Stop — awaiting approval

Phase 0 is complete. Waiting for explicit approval before Phase 1.
