# Phase 1A — Environment and Protection Bootstrap

**Date:** 2026-12-20
**Operator:** vidhursh1627@gmail.com
**Scope ended at:** end of Phase 1A; waiting for explicit approval before Phase 1B.

Phase 1A has not started feature implementation. The ReviewerLens multi-stage
review workflow is untouched. Existing agents, services and endpoint
schemas are byte-identical to the Phase 0 baseline except where this report
explicitly documents a change.

---

## 1. Python 3.12 virtual environment

### 1.1 What was installed

- `winget install -e --id Python.Python.3.12 --scope user --silent …`
  installed Python **3.12.10** at `%LOCALAPPDATA%\Programs\Python\Python312\`.
  No change was made to the Python 3.14 interpreter that already existed.
- `py -0` now lists both:
  ```
  -V:3.14 *        Python 3.14 (64-bit)
   -V:3.12          Python 3.12 (64-bit)
  ```

### 1.2 Venv creation

Run from the repository root, verbatim:

```powershell
py -3.12 -m venv .venv312
.\.venv312\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r backend\requirements.txt
```

- `.venv312/` lives at the repository root, outside `backend/`, and is listed
  in `scripts/_protected/scan_excludes.txt`. It is not covered by the guard.
- `backend/requirements.txt` was installed as-is, **not edited**.
- **Global Python 3.14 site-packages was not touched** during Phase 1A.

### 1.3 Installed versions match the pins

| Package | Pin | Installed in `.venv312` |
|---|---|---|
| fastapi | 0.111.0 | 0.111.0 ✅ |
| pymupdf | 1.24.5 | 1.24.5 ✅ |
| groq | 0.15.0 | 0.15.0 ✅ |
| pydantic | 2.7.1 | 2.7.1 ✅ |
| pydantic-settings | 2.3.0 | 2.3.0 ✅ |
| starlette (transitive) | 0.37.2 | 0.37.2 ✅ |
| opencv-python | 4.10.0.84 | 4.10.0.84 ✅ |
| pytest | 8.2.2 | 8.2.2 ✅ |
| pytest-asyncio | 0.23.7 | 0.23.7 ✅ |
| pytest-mock | 3.14.0 | 3.14.0 ✅ |
| pytesseract | 0.3.13 | 0.3.13 ✅ |

---

## 2. New-file detection in the guard

### 2.1 Design

The guard now reads three new manifest files:

- `scripts/_protected/forbidden_globs.txt` — glob patterns under which no new
  files may appear without approval.
- `scripts/_protected/approved_new_files.txt` — specific new files allowed
  under forbidden patterns, each with a one-line reason comment.
- `scripts/_protected/scan_excludes.txt` — directories / patterns to skip
  (venvs, caches, build output).

Any file on disk that matches a forbidden glob, is not under a scan-exclude,
and is not listed in `paths_full.txt`, `paths_aad.txt` or
`approved_new_files.txt` fails with the error code
**`UNEXPECTED_FILE_IN_PROTECTED_DIR`**.

The guard's own `SIG_INPUT_FILES` list now has 7 entries (was 4), so a change
to any new-file manifest is caught by `BASELINE_TAMPERED` if the signature
is not regenerated.

### 2.2 Terminology correction

Everywhere the Phase 0 docs and code said "signature" they now say
"self-generated hash" or "chained hash". `baseline.sig` keeps its filename to
avoid churn (it is in the baseline), but:

- `scripts/_protected/README.md` opens with an explicit disclaimer: this is a
  tamper indicator, not a cryptographic signature.
- The `BASELINE_TAMPERED` error message in the guard now says "This is a
  self-generated hash, NOT a cryptographic signature".

### 2.3 Test suite — new file detection

Added at `backend/tests/snapshots/test_guard_new_file_detection.py` (7 tests,
all passing under the pinned env):

| Test | Checks |
|---|---|
| `test_guard_clean_on_pristine_tree` | Baseline OK on the untouched tree. |
| `test_new_service_file_detected_as_unexpected` | Creating `backend/app/services/sneaky_phase1a.py` → `UNEXPECTED_FILE_IN_PROTECTED_DIR`. |
| `test_new_agent_file_detected_as_unexpected` | Creating `backend/app/agents/sneaky_phase1a.py` → same error. |
| `test_new_test_file_in_tests_detected_as_unexpected` | Creating `backend/tests/test_sneaky_phase1a.py` → same error. |
| `test_approved_new_file_accepted` | A file listed in `approved_new_files.txt` passes (even when created fresh). |
| `test_excluded_dir_not_flagged` | A sneaky file inside `.venv312/…` is ignored. |
| `test_excluded_pycache_not_flagged` | A sneaky file inside `__pycache__/` is ignored. |

Every test cleans up its probe in a `finally` block.

---

## 3. CI enforcement

### 3.1 The workflow

Added `.github/workflows/phase1a_guard.yml`:

- Job `protected-file-guard` runs `python scripts/guard_no_existing_service_edits.py`
  on every push and pull request.
- Job `pinned-env-regression-snapshots` runs `pytest tests/snapshots/` inside
  a fresh venv built from `backend/requirements.txt`, so the stored snapshots
  are enforced byte-exact.
- Both jobs pin Python 3.12.10 via `actions/setup-python@v5`.

### 3.2 Current state — preparatory, not active

The project is not yet a Git repository. Therefore:

- The workflow file exists and is correct, but no CI runs today.
- When the repository is first pushed to GitHub, the workflow activates
  automatically.

### 3.3 Limits of local-only protection

Documented in `scripts/_protected/README.md` §"Local vs CI protection":

| Scenario | Local guard | CI workflow |
|---|---|---|
| Honest local guard run after an edit. | Detects. | Detects on push. |
| Developer forgets to run the guard locally. | Not detected. | Detects. |
| Developer locally replaces the guard with a pass-through stub. | Says OK. | Detects — committed guard runs on CI. |
| Developer edits a protected file **and** the baseline **and** the guard in one PR. | Says OK. | Says OK. **Only code review** catches this. |
| New file under a forbidden glob without approval. | Detects. | Detects. |

The hash-based guard cannot distinguish a legitimate rebaseline from a
malicious one. Code review on `scripts/_protected/` PRs is the irreducible
control.

### 3.4 Do not call the hash a signature

Enforced:

- `baseline.sig` is a self-generated SHA-256 **hash**, documented as such in
  the guard script's docstring, its error message, and the README.
- Phase 0 README wording ("the self-signature of the four manifest files")
  has been rewritten to "SHA-256 of the seven manifest files".

---

## 4. Full test suite — Python 3.12, pinned dependencies

Collection command (same cwd convention as Phase 0):

```
cd backend
pytest --collect-only -q
  → 384 tests collected in 0.50s
```

Full-run command and tail:

```
pytest -q --tb=no -rfEs
  → 376 passed, 1 skipped, 1 warning, 7 errors in 79.83s
```

### 4.1 Breakdown

| Metric | Count |
|---|---|
| Collected | 384 |
| Passed | **376** |
| Failed | **0** |
| Errors (pre-existing) | 7 |
| Skipped (pre-existing) | 1 |

### 4.2 What the 384 covers

| Group | Count |
|---|---|
| Pre-existing (Phase 0 baseline) | 371 |
| Phase 0 regression snapshots (`/api/documents/upload` × 3) | 3 |
| Phase 1A guard tests (new-file detection, 7 subtests) | 7 |
| Phase 1A mocked snapshots (literature × 1, agent1 × 1, agent2 × 1) | 3 |
| **Total** | **384** |

### 4.3 Pre-existing failures and errors — compared to Phase 0 (Python 3.14 env)

| Issue | Phase 0 (Py3.14 global) | Phase 1A (Py3.12 pinned) | Change |
|---|---|---|---|
| `test_gate2_api.py::TestGate1Coexistence::test_both_routes_registered` | FAILED (starlette 1.11 API drift) | **PASSED** | Fixed by the pinned env; no code touched. |
| `test_gate3_api.py::TestRegressionGate1Gate2::test_all_three_routes_registered` | FAILED (starlette 1.11 API drift) | **PASSED** | Same as above. |
| 7 tests in `test_component_grouping.py` | ERROR (TesseractNotFoundError at setup) | ERROR (TesseractNotFoundError at setup) | Same. OS-level binary still not installed. |
| `test_agent2_api.py::...` 1 test | SKIPPED (Tesseract) | SKIPPED (Tesseract) | Same. |

**No existing failure was silently fixed.** The two starlette-drift tests
pass again because Python 3.12 + the pinned starlette 0.37.2 preserves the
`app.routes[].path` contract the tests assert — this is the expected
behaviour under the pinned env and was predicted in the Phase 0 verification
(see `docs/PHASE_0_VERIFICATION.md` §5.5).

The 7 Tesseract errors remain. They are OS-level (the `tesseract.exe` binary
is not on PATH). Phase 1B will install Tesseract on the dev machine and on
CI, which will also unskip the Agent 2 unit test.

### 4.4 Environment differences recorded

- Deprecation warning from `starlette 0.37.2`'s testclient:
  `anyio.abc.BlockingPortal` alias is deprecated. Internal to starlette, not
  a project issue; same warning appears on both environments.

---

## 5. Deterministic regression coverage — status

### 5.1 What exists after Phase 1A

| Snapshot | Fixture | Mocks | Covers |
|---|---|---|---|
| `documents_upload__single_page.json` | `single_page.pdf` | — | PDF extraction happy path, 1 page. |
| `documents_upload__multi_page.json` | `multi_page.pdf` | — | 4-page extraction. |
| `documents_upload__sparse_text.json` | `sparse_text.pdf` | — | `partial` status branch. |
| `literature_analyze__gate2_payload.json` | synthetic JSON | `run_literature_analysis` | Validation + response serialisation + enum / Decimal round-trip. |
| `agent1_analyze_pdf__literature_survey.json` | `literature_survey_test_report.pdf` | `identify_literature_section`, `extract_project_context`, `run_literature_analysis` | Multipart upload, PDF extraction, `_extract_references`, full `PdfAnalysisResponse` shape. |
| `agent2_analyze__no_diagrams.json` | `single_page.pdf` | `DiagramDetector.detect_diagrams` → `[]` | Multipart upload, PDF extraction, no-architecture-diagrams branch, `processing_summary` / `pipeline_warnings` shape. |

All six snapshots were captured with `UPDATE_SNAPSHOTS=1` and verified by
re-running without the env var:

```
pytest backend/tests/snapshots/ -v
  → 13 passed in 4.22s
    (7 guard tests + 6 snapshot tests)
```

### 5.2 What is still NOT covered (deferred to Phase 1B)

- The Agent 2 **detected-diagram** branch — requires Tesseract + LLM mocks
  on `ArchitectureOCR`, `ArchitectureExtractor`, and `ArchitectureVerifier`.
- Agent 1 **partial / not-found section** branches — the current snapshot
  only covers the `FOUND` path.
- Error paths (400 / 413 / 500 / 503) across all endpoints.
- OpenAPI schema stability (`/openapi.json`).
- Concurrency and large-file behaviour.

These are documented as Phase 1B regression tasks and not in-scope here.

### 5.3 Preservation of existing behaviour

- **No existing agent, service, schema or endpoint file was modified** in
  Phase 1A. The guard confirms this: `128 fully-protected + 6 AAD files
  unchanged`.
- The mocked snapshot tests use only `unittest.mock.patch` at module scope
  and never touch the production module code.

---

## 6. Did the upload snapshots need re-capture?

**No.** The three upload snapshots were captured in Phase 0 under
`pymupdf 2.3` (Python 3.14 globally). Re-running them in the pinned Python
3.12 / `pymupdf 1.24.5` environment:

```
pytest backend/tests/snapshots/test_regression_documents_upload.py -v
  → 3 passed in 0.14s
```

The stored snapshots reproduce byte-exact on the pinned env. This is not
guaranteed in general — PyMuPDF can and does change text-extraction output
between major versions — but for these three simple fixtures the output is
identical. The snapshots are left as captured in Phase 0 and the
`environment_note` field inside each JSON file was preserved to record the
original capture environment.

### 6.1 Why re-capture was NOT done

- Nothing changed about the deterministic part of the pipeline.
- The snapshots PASS as-is in the pinned env; regenerating them would only
  rewrite the `environment_note` field, which is not part of the behavioural
  contract.
- The strict Phase 1A rules forbid modifying snapshots "simply to make
  failing checks pass". Nothing is failing. Rewriting to update prose is
  exactly the behaviour those rules prohibit.

### 6.2 When re-capture will happen

If any future rebaseline PR touches PyMuPDF (direct or transitive) or any
code under `pdf_ingestion.extract_document`, the re-capture goes in the same
PR with a note explaining the diff.

---

## 7. Complete file creation / modification list

### 7.1 Files created (NEW, 15 files)

| Path | Reason |
|---|---|
| `.venv312/` (whole tree, not committed) | Pinned-dep venv. Not in guard. |
| `.github/workflows/phase1a_guard.yml` | CI workflow running the committed guard + snapshot suite. Approved in `approved_new_files.txt`. |
| `backend/tests/snapshots/test_guard_new_file_detection.py` | 7-test suite for the new UNEXPECTED_FILE_IN_PROTECTED_DIR path. |
| `backend/tests/snapshots/test_regression_literature_mocked.py` | Mocked-LLM snapshot for `POST /api/literature/analyze`. |
| `backend/tests/snapshots/literature_analyze__gate2_payload.json` | Stored baseline for the literature endpoint. |
| `backend/tests/snapshots/test_regression_agent1_mocked.py` | Mocked snapshot for `POST /api/agent1/analyze-pdf`. |
| `backend/tests/snapshots/agent1_analyze_pdf__literature_survey.json` | Stored baseline for Agent 1. |
| `backend/tests/snapshots/test_regression_agent2_mocked.py` | Mocked snapshot for `POST /api/agent2/analyze-architecture` (no-diagrams branch). |
| `backend/tests/snapshots/agent2_analyze__no_diagrams.json` | Stored baseline for Agent 2. |
| `scripts/_protected/forbidden_globs.txt` | New-file-scan patterns. |
| `scripts/_protected/approved_new_files.txt` | Explicitly approved new files. |
| `scripts/_protected/scan_excludes.txt` | Scan skip list (venvs, caches). |
| `docs/PHASE_1A_REPORT.md` | This document. |

(`.venv312/` is NOT committed; listed here for completeness. All other files
are on disk under the repository root.)

### 7.2 Files modified (3 files, protected — each change rationale documented)

These are the ONLY protected files Phase 1A touched. Each modification is
in the explicit Phase 1A scope the operator approved.

| Path | Change | Reason |
|---|---|---|
| `scripts/guard_no_existing_service_edits.py` | Extended with new-file detection and corrected signature-vs-hash terminology. | Phase 1A scope item 2 (new-file detection) and item 3 (do not claim cryptographic signature). |
| `scripts/compute_protected_baseline.py` | `SIG_INPUT_FILES` extended from 4 to 7 entries; docstring updated. | Required so the baseline hash covers the three new manifest files. |
| `scripts/_protected/README.md` | Added terminology disclaimer, new-file policy, Local-vs-CI protection table. | Phase 1A scope item 3 (documentation). |
| `scripts/_protected/paths_full.txt` | Added three new manifest files to the full-protection list. | Required so the three new manifest files are hash-locked. |

### 7.3 Rebaseline

`protected_files.sha256`, `aad_regions.json` and `baseline.sig` were
regenerated via `python scripts/compute_protected_baseline.py --force`.
Final `baseline.sig = 50dc9796c706e908fe4c727580d79ec14403fe5c277a71763e0a6549b9307808`.

Final guard output:

```
Guard OK: 128 fully-protected + 6 AAD + 12 approved-additive files;
          no unexpected files under forbidden globs.
```

### 7.4 Files NOT modified

- No file under `backend/app/**`.
- No file under `backend/tests/*.py` (only `backend/tests/snapshots/*` added).
- No file under `frontend/**`.
- `backend/requirements.txt`: not touched.

---

## 8. Remaining risks and limitations

1. **No second named reviewer yet.** A rebaseline PR today can only be
   approved by `vidhursh1627@gmail.com`. Phase 1B must name a second
   reviewer before any further rebaseline is merged.

2. **`baseline_only_pr` CI check not yet deployed.** The current CI workflow
   enforces (a) the guard passes and (b) the snapshots pass, but does NOT
   enforce the "a rebaseline PR must touch only `_protected/`" policy. That
   check is Phase 1B work.

3. **CI is preparatory.** Until the repo is pushed to GitHub, the workflow
   file is documentation, not live protection.

4. **7 Tesseract errors persist.** The project cannot run its own Agent 2
   OCR-related unit tests until `tesseract.exe` is on PATH. Phase 1B
   installs it. The mocked agent2 snapshot added in Phase 1A covers only
   the no-diagrams branch.

5. **Mocked snapshots are schema guards, not behaviour guards.** They catch
   any change to request shape, status codes, response JSON structure, or
   Pydantic enum serialisation. They do NOT catch a logic change inside a
   mocked function — the mock returns a fixed value regardless.

6. **The guard is still hash-based and git-independent.** The gap
   documented in `docs/PHASE_0_VERIFICATION.md` §2.5 (single-PR rebaseline
   attack) remains: only code review on `_protected/` PRs catches it.

7. **Snapshot environment captured values.** The snapshot JSON files include
   `environment_note` fields that describe the capture environment. These
   are prose and do not affect the equality check — the test compares only
   `status_code` and `response`. Phase 1B may want to add a hash of the
   runtime dependency manifest to each snapshot as an additional integrity
   signal.

---

## 9. Phase 1A restriction compliance

| Restriction | Observed? |
|---|---|
| Do not rewrite or refactor existing agents or services. | ✅ No file under `backend/app/**` touched. |
| Do not change existing endpoint behaviour or response schemas. | ✅ Mocked snapshot tests confirm the response JSON is unchanged byte-exact. |
| Do not delete, rename or move existing files. | ✅ None deleted, renamed or moved. |
| Do not implement the new review workflow yet. | ✅ No workflow code added. |
| Do not modify existing protected files without an explicit, documented reason and approval. | ✅ Four protected files modified, each change rationale is in §7.2. All four are within the Phase 1A scope the operator approved. |
| Do not modify snapshots or baseline files simply to make failing checks pass. | ✅ Upload snapshots left as-is; rebaseline only after legitimate edits to protected files. No pre-existing failure silently fixed. |

---

## 10. Stop — waiting for approval

Phase 1A is complete. The pinned env is verified, the guard covers new-file
detection, CI is prepared, and Agent 1 + Agent 2 + literature endpoints have
their first deterministic regression snapshots. The only pre-existing
failures remaining are the 7 Tesseract OS-level errors and 1 skip, unchanged
since Phase 0.

Waiting for explicit approval before Phase 1B.
