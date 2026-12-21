# Phase 0 — Verification pass

Date: 2026-12-20. Verifier: vidhursh1627@gmail.com. Environment: Windows 10 Pro,
Python 3.14.7, pytest 9.1.1, not a git repository.

Every command, output, and discrepancy is recorded below. No existing file was
modified; no snapshot or baseline was regenerated to make a check pass.

---

## 1. Was the original 371-test count genuine?

**Yes — proven by collecting with and without the new `tests/snapshots/` directory.**

Commands and results (cwd = `backend/`):

```
pytest --collect-only -q
  → 374 tests collected in 0.38s

pytest --collect-only -q --ignore=tests/snapshots
  → 371 tests collected in 0.35s

pytest --collect-only -q tests/snapshots
  → 3 tests collected in 0.02s
```

The 371 pre-existing count in the Phase 0 report is genuine. Deducting the three
tests under `tests/snapshots/` (the only directory created by Phase 0) returns
exactly 371. No baseline correction is required.

---

## 2. Guard implementation — property-by-property

Ran six tests against the live guard `scripts/guard_no_existing_service_edits.py`.
All tamper probes left the project files restored to their original state
afterwards (verified by a final clean run).

### 2.1 Full-protection paths

Command and probe:

```
Tamper:  append b'\n# t\n' to backend/app/services/scoring.py
Run:     python scripts/guard_no_existing_service_edits.py
Output:  rc=1
         Guard failed:
           PROTECTED_FILE_CHANGED: backend/app/services/scoring.py
             expected 89847102…0f83d
             found    9ab84ee2…6973
Restore: file written back; re-run → "Guard OK: 125 fully-protected …"
```

Verdict: ✅ full-protection path handling works.

### 2.2 AAD paths

Command and probe:

```
Tamper:  append b'\n// t\n' to frontend/src/shared/components/Header.tsx
Run:     python scripts/guard_no_existing_service_edits.py
Output:  rc=1
         Guard failed:
           AAD_FILE_CHANGED_OUTSIDE_ALLOWED_REGION: frontend/src/shared/components/Header.tsx
             expected (stripped) ea28d889…22e1
             found    (stripped) d56bfa71…0dcde
Restore: file written back; re-run → clean.
```

Verdict: ✅ AAD path handling works. For Phase 0 `allowed_regions` is empty, so
the comparison reduces to a full-file hash check, as designed.

### 2.3 Manifest integrity

Command and probe:

```
Tamper:  write 64 zeroes + '\n' to scripts/_protected/baseline.sig
Run:     python scripts/guard_no_existing_service_edits.py
Output:  rc=1
         BASELINE_TAMPERED: scripts/_protected/baseline.sig does not match
           the computed signature of the four manifest files. …
           expected: 54f7d0d4…bffb7
           found:    00000000…00000
Restore: original written back; re-run → clean.
```

Verdict: ✅ manifest integrity works. Any change to `paths_full.txt`,
`paths_aad.txt`, `protected_files.sha256` or `aad_regions.json` that is not
accompanied by a matching `baseline.sig` update is detected.

### 2.4 Newly created files inside protected directories

**This is an explicit limitation of the current guard.**

Command and probe:

```
Create:  backend/app/services/sneaky_phase0_test.py  (one-line file)
Run:     python scripts/guard_no_existing_service_edits.py
Output:  rc=0
         Guard OK: 125 fully-protected + 6 AAD files unchanged.
Cleanup: unlink sneaky file.
```

Verdict: ⚠️ **The guard does NOT detect brand-new files added to otherwise
protected directories.** It is a whitelist checker (paths in
`paths_full.txt` / `paths_aad.txt`) and has no view of what else may exist
alongside those paths.

Mitigation for Phase 1 (planned, not implemented in Phase 0 — see §7):

- Add `scripts/_protected/forbidden_globs.txt` listing patterns under which
  **no new files** may appear, e.g. `backend/app/services/**/*.py`,
  `backend/app/agents/**/*.py`.
- Extend the guard with a `scan_for_new_files()` step that checks each glob
  and fails any match that is not already in `paths_full.txt` or
  `paths_aad.txt` with a new error code `UNEXPECTED_FILE_IN_PROTECTED_DIR`.
- Add tests: creating any new file under those globs makes the guard fail.

This limitation is NOT fixed in Phase 0 because fixing it requires new guard
logic and a new manifest file, which is Phase 1 implementation work. Phase 0
documents it explicitly instead of silently leaving it unlabelled.

### 2.5 Can modifying the guard itself bypass protection?

Partially, with important nuance. Command and probe:

```
Step A: Replace scripts/guard_no_existing_service_edits.py locally with
        a 3-line stub that just prints "Guard OK: …" and exit(0).
Step B: Also tamper backend/app/services/scoring.py.
Step C: Run the (fake, local) guard.
        Output: rc=0 "Guard OK: 125 fully-protected + 6 AAD files unchanged."
Step D: Restore the guard (leaving the tampered service file in place).
        Output: rc=1
                Guard failed:
                  PROTECTED_FILE_CHANGED: backend/app/services/scoring.py
                    expected 89847102…0f83d
                    found    2f643279…4c2c8
```

Verdict:

- ✅ If the on-disk guard matches the committed version, it reliably detects
  changes to protected files — including changes to itself: the guard is
  listed in `paths_full.txt`, so a modified guard that is run while **also**
  installed on disk fails its own hash check.
- ⚠️ If the guard is swapped for a trivial pass-everything stub **and** run
  in that form, it says OK. Protection therefore depends on **CI running
  the committed guard**, not whatever happens to be on disk in a PR.
- ⚠️ A single PR that modifies the guard, protected files, AND regenerates
  the baseline **passes** the guard trivially. The only backstop is the
  policy in [scripts/_protected/README.md](../scripts/_protected/README.md)
  that a rebaseline PR must touch only `_protected/` and must be approved
  by a named reviewer. Mechanical enforcement (the `baseline_only_pr` CI
  check) is Phase 1 work.

Phase 0 does not silently plug this gap. It documents it so that Phase 1 is
required to implement the `baseline_only_pr` CI check before the hash guard
is considered a merge gate rather than an advisory.

---

## 3. Snapshot tests do not silently regenerate

Four probes under the test harness `backend/tests/snapshots/test_regression_documents_upload.py`
with `UPDATE_SNAPSHOTS` **unset** in the subprocess environment.

### 3.1 Clean run

```
cd backend
pytest tests/snapshots/ -v --tb=short
  → 3 passed, 1 warning in 0.07s
```

### 3.2 Stored snapshot tampered (expected text changed)

```
Tamper:  set response.extracted_text = "TAMPERED EXPECTED" in
         backend/tests/snapshots/documents_upload__single_page.json
Env:     UPDATE_SNAPSHOTS unset
Run:     pytest tests/snapshots/ -x --tb=line -q
Output:  rc=1
         FAILED tests/snapshots/test_regression_documents_upload.py::
             test_documents_upload_regression[single_page.pdf]
Was the file rewritten? NO — "stored snapshot still contains the tamper: True"
Restore: original bytes written back.
```

### 3.3 Stored snapshot deleted

```
Delete:  backend/tests/snapshots/documents_upload__multi_page.json
Env:     UPDATE_SNAPSHOTS unset
Run:     pytest tests/snapshots/ -x -k multi_page --tb=line -q
Output:  rc=1
         FAILED test_documents_upload_regression[multi_page.pdf]
         AssertionError: Snapshot file missing: …documents_upload__multi_page.json
Was the file silently recreated? NO — "file silently recreated: False"
Restore: original bytes written back.
```

### 3.4 Final clean run after both restorations

```
pytest tests/snapshots/ -q --tb=short
  → 3 passed, 1 warning in 0.08s
```

Verdict: ✅ snapshots fail hard on either tamper or deletion, and the
UPDATE_SNAPSHOTS=1 path is the only one that writes the file. The test
behaviour matches what the Phase 0 report claimed.

---

## 4. No existing application file has changed

Two independent proofs.

### 4.1 The guard

```
python scripts/guard_no_existing_service_edits.py
  → Guard OK: 125 fully-protected + 6 AAD files unchanged.
```

### 4.2 Independent hasher (does not use the guard code)

For every path in `scripts/_protected/protected_files.sha256`, directly recompute
`sha256(bytes)` and compare:

```
Baseline entries      : 125
Files missing on disk : 0
Hash mismatches       : 0
```

Spot-checked five non-app files (`backend/pytest.ini`, `frontend/package.json`,
`frontend/vite.config.ts`, `scripts/compute_protected_baseline.py`,
`scripts/guard_no_existing_service_edits.py`): all expected hashes match
actual byte-exact.

Verdict: ✅ zero drift against the Phase 0 baseline.

---

## 5. Python 3.12 virtual-environment setup for Phase 1

### 5.1 Current machine state

```
py -0
  → -V:3.14 *        Python 3.14 (64-bit)
```

**Python 3.12 is not installed.** The developer will need to install it before
creating the venv. The pins in `backend/requirements.txt` were originally
chosen against Python 3.10/3.11/3.12; `pymupdf 1.24.5` publishes wheels for
those versions.

### 5.2 One-off installer step (operator, not Claude)

Install Python 3.12 (anything from 3.12.0 onwards works for the pinned deps):

```powershell
winget install -e --id Python.Python.3.12 --scope user
```

or download from <https://www.python.org/downloads/release/python-312x/> and
tick "Install launcher for all users". Verify:

```powershell
py -3.12 --version     # expected: Python 3.12.x
```

### 5.3 Create the venv alongside the project (do NOT edit requirements.txt)

All commands are run from the repository root
(`C:\Users\91741\Desktop\FYP\reviewerLens`):

```powershell
py -3.12 -m venv .venv312
.\.venv312\Scripts\Activate.ps1
python --version                          # 3.12.x
python -m pip install --upgrade pip
python -m pip install -r backend\requirements.txt
```

Nothing in `backend/requirements.txt` is modified: the file is installed, not
edited. The venv folder `.venv312/` lives outside the protected baseline and
outside `backend/`, so it does not affect the guard.

### 5.4 Add the venv to the guard's "do not scan" set (Phase 1)

In Phase 1, when `scan_for_new_files()` is added (§2.4 above), it must
exclude `/.venv312/`, `node_modules/`, `__pycache__/` and other build
directories. The exclusions live in `scripts/_protected/scan_excludes.txt`.

### 5.5 Running tests inside the venv

```powershell
cd backend
pytest -q
```

Expected outcome under Python 3.12 + the pinned versions:

- Tests (2) that failed under starlette 1.11 (`test_both_routes_registered`
  and `test_all_three_routes_registered`) are expected to PASS, because
  fastapi 0.111 brings in starlette 0.37 whose `app.routes` entries still
  have `.path`. Phase 1 must RE-CAPTURE the regression snapshots under the
  pinned versions before using Python 3.12 as the canonical dev env, and
  record whether the two failing tests then pass.
- Tests (7) that error on Tesseract still error unless Tesseract OCR is
  installed. Tesseract installation is independent of Python version.

### 5.6 What NOT to do

- Do not run `pip install …` outside the venv (would mutate the global
  Python 3.14 site-packages the way Phase 0 had to).
- Do not edit `backend/requirements.txt` to loosen the pins. If a pin needs to
  change for Phase 1, that is a separate reviewed change with a rebaseline.
- Do not commit the `.venv312/` folder.

---

## 6. Regression coverage limitations — explicit

The Phase 0 regression harness covers exactly **one** endpoint and three input
PDFs. Everything else is uncovered. The full list is:

### 6.1 What IS covered (byte-exact JSON comparison)

| Endpoint | Fixtures | Snapshots |
|---|---|---|
| `POST /api/documents/upload` | `single_page.pdf`, `multi_page.pdf`, `sparse_text.pdf` | 3 |

Determinism: full. No LLM, no OCR, no network. PyMuPDF text extraction is the
only varying component and is pinned by the installed version (currently
2.3, not the pinned 1.24.5 — see §5.5).

### 6.2 What is NOT covered — Agent 1 (`POST /api/agent1/analyze-pdf`)

Uncovered because the current pipeline calls a live LLM for several stages:

- Section identifier LLM fallback — triggered when deterministic heading
  matching does not find a required section. Covered by unit tests, not by a
  regression snapshot of the live endpoint.
- Project-context extractor LLM fallback — same pattern.
- `literature_agent.run_literature_analysis()` composed pipeline — exercises
  `paper_analysis`, `topic_analysis`, `objective_alignment`, `research_gap`,
  `recommendations`, each of which issues at least one LLM call.
- Scoring — deterministic internally but takes LLM-produced inputs.
- Status enums (`FOUND`, `PARTIAL`, `AMBIGUOUS`, `NOT_FOUND`,
  `VerificationStatus.*`) — not asserted end-to-end.
- Reference extraction (`_extract_references` in `api/agent1.py`) IS
  deterministic and testable without an LLM; it could be snapshot-covered
  separately in Phase 1 by mocking `literature_agent.run_literature_analysis`.
- Error responses: 400 on missing/empty file, 400 on non-PDF, 413 on oversize,
  500 on PyMuPDF failure — none of these paths have a regression snapshot.

Phase 1 addition: a mocked-LLM regression test that runs
`POST /api/agent1/analyze-pdf` with `literature_survey_test_report.pdf` and
asserts the deterministic parts (`extraction`, `sections`, `references`
plus any `verification_status` values that do not depend on LLM output).

### 6.3 What is NOT covered — Agent 2 (`POST /api/agent2/analyze-architecture`)

Uncovered because the pipeline calls Tesseract OCR and a live LLM:

- Diagram detection on the uploaded PDF (OpenCV — deterministic but uncovered
  by a live-endpoint snapshot).
- Architecture OCR — requires Tesseract binary; currently absent on this
  machine, which is why 7 tests error.
- Architecture extraction / component grouping — covered only by the 7 erroring
  unit tests.
- Architecture evidence — deterministic but downstream of OCR output.
- Architecture verification — LLM only.
- Verification status enum (`CONSISTENT`, `INCONSISTENT`, `INSUFFICIENT_EVIDENCE`)
  — not asserted end-to-end.
- Error paths (invalid PDF, no diagram, OCR failure) — none snapshotted.

Phase 1 addition: after Tesseract is available on dev + CI machines, add a
regression test that uses `create_test_pdf_bytes()` plus mocks for both
`llm_client.chat_json` and `pytesseract.image_to_string`. Snapshot the full
`Agent2AnalysisResponse` for the mocked outputs.

### 6.4 What is NOT covered — `POST /api/literature/analyze`

Uncovered for the same reason as Agent 1: LLM-dependent stages. The existing
`test_gate2_api.py` already mocks the LLM for unit assertions but does not
snapshot the full response. Phase 1 should add one such snapshot.

### 6.5 What is NOT covered — anything else

- `/health` — asserted by existing unit tests, not snapshot-covered. Trivial;
  not required.
- CORS behaviour — not covered.
- Concurrent uploads — not covered.
- Large-file behaviour (above and at `MAX_UPLOAD_MB`) — not covered.
- Non-ASCII filenames and Unicode content inside PDFs — partially covered by
  the existing extraction unit tests, not snapshot-covered.
- OpenAPI schema stability (the `/openapi.json` document) — not covered. A
  trivial regression snapshot would help detect accidental breaking changes
  to request/response schemas but was not added in Phase 0.

### 6.6 What the snapshots do and do not mean

- ✅ They prove `POST /api/documents/upload` returns byte-exact JSON for three
  inputs under the current installed PyMuPDF.
- ❌ They do not prove the other three endpoints are unchanged — their
  behaviour is only as protected as their existing unit tests make it, plus
  the hash baseline on their source code.
- ❌ They do not guarantee the full suite passes on a correctly pinned env.
  A clean-env run under Python 3.12 + the pinned versions is a Phase 1
  bootstrap deliverable (see §5.5), with its result recorded alongside the
  Phase 0 baseline report.

---

## 7. What the Phase 0 verification does and does not establish

| Property | Established by Phase 0 verification? |
|---|---|
| Project files are byte-identical to the baseline. | ✅ (§4) |
| The 371-test baseline is genuine. | ✅ (§1) |
| The guard catches full-protection tampers. | ✅ (§2.1) |
| The guard catches AAD tampers (with empty allowed_regions). | ✅ (§2.2) |
| The guard catches manifest tampers. | ✅ (§2.3) |
| The guard catches new files added into protected directories. | ❌ — documented limitation (§2.4). Phase 1 adds `forbidden_globs.txt` + `scan_for_new_files()`. |
| The guard cannot be bypassed by swapping it. | Partially — committed-guard-on-CI assumption is required (§2.5). Phase 1 adds `baseline_only_pr` CI check. |
| Snapshots fail hard and never silently regenerate. | ✅ (§3) |
| Python 3.12 venv setup is documented. | ✅ (§5) |
| Regression coverage limits are listed. | ✅ (§6) |

---

## 8. No file-change summary needed

This verification pass added ONE file: `docs/PHASE_0_VERIFICATION.md` (this
document). Nothing else. The Phase 0 baseline is unchanged and the guard
still reports clean:

```
python scripts/guard_no_existing_service_edits.py
  → Guard OK: 125 fully-protected + 6 AAD files unchanged.
```

Awaiting explicit approval before Phase 1.
