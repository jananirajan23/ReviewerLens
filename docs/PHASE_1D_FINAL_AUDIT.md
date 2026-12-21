# Phase 1D — Final Read-Only Remediation Audit

**Date:** 2026-12-21
**Scope:** Read-only audit of the Phase 1D remediation before rebaseline
approval. **No files modified.** No baseline recomputation.

---

## 1. Code diff audit

### 1.1 `backend/app/review/agent2_runner.py` — AV per-diagram loop (lines 205-243)

**Before (pre-Phase-1D):**

```python
for candidate in architecture_diagrams:
    try:
        image_bytes = detector.extract_diagram_image(
            shared.pdf_bytes, candidate.page,                 # Defect 1
        )
    except Exception as exc:
        logger.warning("Diagram image extraction failed on page %s: %s",
                       candidate.page, exc)
        continue

    try:
        import io
        import numpy as np
        from PIL import Image
        pil_image = Image.open(io.BytesIO(image_bytes)).convert("RGB")   # Defect 2
        np_image = np.array(pil_image)
    except Exception as exc:
        logger.warning("Diagram image decode failed on page %s: %s",
                       candidate.page, exc)
        continue

    components, connections = extractor.extract(np_image, page=candidate.page)
```

**After (current on-disk state):**

```python
for candidate in architecture_diagrams:
    try:
        np_image = detector.extract_diagram_image(
            shared.pdf_bytes, candidate,                      # Defect 1 fixed
        )
    except Exception as exc:
        logger.warning("Diagram image extraction failed on page %s: %s",
                       candidate.page, exc)
        continue

    if np_image is None:
        logger.warning(
            "Diagram image extraction returned no image on page %s",
            candidate.page,
        )
        continue

    try:
        import numpy as np
        if not isinstance(np_image, np.ndarray):
            raise TypeError(
                f"extract_diagram_image returned {type(np_image).__name__}, "
                "expected numpy.ndarray"
            )
        if np_image.size == 0:
            raise ValueError("extracted image is empty")
        if np_image.ndim == 2:
            np_image = np.stack([np_image] * 3, axis=-1)        # grayscale → RGB
        elif np_image.ndim == 3 and np_image.shape[2] == 4:
            np_image = np_image[:, :, :3]                       # RGBA → RGB (drop α)
        elif np_image.ndim != 3 or np_image.shape[2] != 3:
            raise ValueError(f"unexpected image shape {np_image.shape}")
    except Exception as exc:
        logger.warning("Diagram image normalisation failed on page %s: %s",
                       candidate.page, exc)
        continue

    components, connections = extractor.extract(np_image, page=candidate.page)
```

### 1.2 Verdict on each required property

| Required property | Evidence | Verdict |
|---|---|---|
| Full `DiagramCandidate` object passed, not `candidate.page` | Line 207: `detector.extract_diagram_image(shared.pdf_bytes, candidate,)`. | **PASS** |
| NumPy image data handled directly (no `BytesIO` round-trip) | Lines 215-237: return value assigned to `np_image` and inspected via `isinstance`/`.ndim`/`.shape`. No `io.BytesIO`, no `Image.open`, no `np.array(pil_image)`. | **PASS** |
| Grayscale normalised to 3-channel | Line 230: `np_image = np.stack([np_image] * 3, axis=-1)`. | **PASS** |
| RGBA alpha stripped to RGB | Line 232: `np_image = np_image[:, :, :3]`. | **PASS** |
| RGB passes through unchanged | Neither `ndim == 2` nor `shape[2] == 4` matches → branch falls through to extractor with image unchanged. | **PASS** |
| None return handled gracefully | Lines 214-219: explicit `if np_image is None` with `continue`. | **PASS** |
| Empty array handled gracefully | Line 224: `if np_image.size == 0: raise ValueError(...)` caught by outer `except Exception` → `continue`. | **PASS** |
| Non-ndarray return handled | Lines 220-223: `isinstance(np_image, np.ndarray)` check raises `TypeError`, caught by outer `except Exception` → `continue`. | **PASS** |
| Unexpected shape (e.g. 5-channel) handled | Line 233: `elif np_image.ndim != 3 or np_image.shape[2] != 3: raise ValueError`. | **PASS** |
| Warning emitted on each skip | Three `logger.warning(...)` sites with `candidate.page` interpolated. | **PASS** |
| Downstream `extractor.extract(np_image, page=candidate.page)` call unchanged | Line 243 identical signature. | **PASS** |
| Candidate iteration order unchanged | Outer loop still `for candidate in architecture_diagrams`. | **PASS** |
| `evidence_builder`, `verifier` call sites unchanged | Lines 244-258 identical (not shown here). | **PASS** |
| `DiagramDetector.extract_diagram_image` method untouched | Live SHA of `backend/app/services/diagram_detection.py` matches the protected hash `1d45445874d6a4b39f8e2e53362fe2fa0fcf0770e0778c63d537cd14a69d757e`. | **PASS** |

### 1.3 Weakness — minor

The `type(np_image).__name__` check captures what was returned, but the
subsequent `except Exception` branch logs only a warning. A caller
receiving a persistent bad return type would see every diagram skipped
with no `status` escalation beyond the existing "All detected
architecture diagrams failed image extraction." line. Current Phase 1B
contract keeps AV at `FAILED` in this case, which is acceptable, but
there is no counter or metric distinguishing "defective wiring" from
"no-image-on-page". Not a defect; worth noting.

### 1.4 Unrelated-behaviour check

- Candidate filtering (`c.detection_status == ARCHITECTURE`) — unchanged.
- `SharedDocument.diagram_candidates()` caching — unchanged.
- `ArchitectureExtractor(tesseract_cmd=TESSERACT_CMD)` constructor —
  unchanged (still raises `ArchitectureOCRError` when tesseract is
  missing, and is still caught and surfaced as AV=FAILED).
- `EvidenceBuilder()` / `ArchitectureVerifier(llm_client=...)` call
  sites — unchanged.
- `Agent2SubStageOutcome(...)` construction — unchanged.
- `Agent2AvPayload` fields — unchanged.
- MA path — unchanged (confirmed by independence tests in §2).
- Shutdown / semaphore / detached-exception logging in
  `backend/app/review/concurrency.py` and `orchestrator.py` — not
  touched.

**Verdict: no unrelated behaviour was changed.**

---

## 2. Regression-test audit

### 2.1 Mocking boundaries used by the test module

| Patch target | Why mocked | Not mocked |
|---|---|---|
| `LLMClient.chat_json` | No Groq credentials in env. | — |
| `retrieve_metadata_for_references` (literature_agent + metadata_service) | No outbound network. | — |
| `ArchitectureExtractor.__init__` (in some tests) | No tesseract binary. | — |
| `ArchitectureExtractor.extract` (all tests) | OCR output not relevant to this phase. | — |
| — | — | `DiagramDetector.detect_diagrams` (real) |
| — | — | `DiagramDetector.extract_diagram_image` — **the Defect-1 boundary; spied, not replaced, in Test C** |
| — | — | `EvidenceBuilder.build_evidence` (real in Test C) |
| — | — | `ArchitectureVerifier.verify` (real in Test C; only its inner `chat_json` is mocked) |
| — | — | Pydantic schema construction, PyMuPDF `fitz.open` + `load_page` + `extract_image`, numpy array handling — **the Defect-2 boundary** |

The Defect-1 boundary (`agent2_runner → extract_diagram_image`) is
NEVER replaced by a mock — only spied. The Defect-2 boundary (numpy
handling in `agent2_runner`) is also never mocked around, because
`agent2_runner.py` is called directly through the real orchestrator.

### 2.2 Test-by-test breakdown

| # | Test | What it asserts | Mocked | Real | Proof |
|---|---|---|---|---|---|
| 1 | `test_defect_1_extract_diagram_image_receives_full_candidate` | Second arg to `extract_diagram_image` is `DiagramCandidate`, not `int`; `page` and `diagram_id` are present on that arg. | `LLMClient.chat_json`, metadata fetch, `ArchitectureExtractor` class (replaced with a `MagicMock`), `DiagramDetector.extract_diagram_image` (replaced with `spy` that captures arg type). | `DiagramDetector.detect_diagrams` (real), orchestrator, agent2_runner body up to the extraction call. | `captured["second_arg_type"] == "DiagramCandidate"` and `captured["page"] == 4`. |
| 2 | `test_defect_2_numpy_image_shapes_are_handled[rgb]` | RGB numpy image `(200,200,3)` reaches `ArchitectureExtractor.extract` as `(H, W, 3)`. | `chat_json`, metadata, `ArchitectureExtractor` (MagicMock), `extract_diagram_image` (returns the chosen numpy shape). | Agent2 runner's numpy-handling branches (the Defect-2 code). | `seen_image_shape["ndim"] == 3 and shape[2] == 3`. |
| 3 | `test_defect_2_numpy_image_shapes_are_handled[grayscale]` | Grayscale numpy `(200, 200)` is promoted to 3-channel before reaching the extractor. | Same as #2. | Same as #2 — exercises the `ndim == 2` branch at line 230. | Same assertion. |
| 4 | `test_defect_2_numpy_image_shapes_are_handled[rgba]` | RGBA numpy `(200, 200, 4)` has alpha stripped before reaching the extractor. | Same as #2. | `ndim == 3 and shape[2] == 4` branch at line 232. | Same assertion. |
| 5 | `test_defect_2_none_image_is_skipped_gracefully` | `None` return from `extract_diagram_image` does not crash; AV reports `failed`; MA independently reaches a terminal status. | `chat_json`, metadata, `extract_diagram_image → None`. | Agent2 runner's `if np_image is None: continue` branch at lines 214-219. | `resp.status_code == 200`; `av["status"] == "failed"`; MA status is `"completed"` or `"failed"`. |
| 6 | `test_defect_2_empty_array_is_skipped_gracefully` | Zero-sized numpy `(0, 0, 3)` does not crash. | `chat_json`, metadata, `extract_diagram_image → np.zeros((0,0,3))`. | Agent2 runner's `np_image.size == 0 → ValueError → caught → continue` path. | `resp.status_code == 200`; `av["status"] == "failed"`. |
| 7 | `test_complete_av_pipeline_on_r1_fixture` | End-to-end AV on the real R1 fixture — DiagramDetector detects the embedded diagram, the correct DiagramCandidate reaches image extraction, image extraction returns a usable image, ArchitectureExtractor is called, EvidenceBuilder runs for real, ArchitectureVerifier runs for real, AV result is in the response. | `LLMClient.chat_json`, metadata, `ArchitectureExtractor.__init__` (no-op, bypasses tesseract), `ArchitectureExtractor.extract` (returns 7 canned components + 6 canned connections). | `DiagramDetector.detect_diagrams` (spied), `DiagramDetector.extract_diagram_image` (spied — real method body runs on the fixture's PDF bytes), `EvidenceBuilder.build_evidence` (spied — real), `ArchitectureVerifier.verify` (spied — real logic; only its inner `chat_json` is mocked). | Seven assertions in sequence: `hits["detect"] >= 1`, `hits["candidate_arg_type"] == "DiagramCandidate"`, `hits["image_shape"]` is non-None 3-tuple with last dim == 3, `hits["extract"] >= 1`, `hits["evidence"] >= 1`, `hits["verify"] >= 1`, `av["status"] in {"completed", "partial"}`, `av_payload["diagrams_detected"] >= 1`. |
| 8 | `test_independence_av_ok_ma_ok` | AV completed/partial, MA completed. | `extract_diagram_image → np.full((200,200,3))`, `chat_json`, metadata, `ArchitectureExtractor` init/extract. | agent2_runner's full AV path and MA path (concurrently via `asyncio.gather`). | `av.status ∈ {completed, partial}` and `ma.status == "completed"`. |
| 9 | `test_independence_av_fails_ma_ok` | AV failed (None image), MA still completed. | Same as #8 except `extract_diagram_image → None`. | Same — this is the critical independence check. | `av.status == "failed"` and `ma.status == "completed"`. |
| 10 | `test_independence_av_ok_ma_fails` | AV ok, MA failed (induced `RuntimeError` inside the MA chat_json call). | Same as #8 plus a conditional `RuntimeError` when `chat_json` system prompt matches `"module … alignment"`. | agent2_runner MA exception path. | `av.status ∈ {completed, partial}` and `ma.status == "failed"`. |
| 11 | `test_independence_both_fail` | AV failed + MA failed independently. | Combination of #9 and #10. | Both failure paths. | `av.status == "failed"` and `ma.status == "failed"`. |

### 2.3 Test-C detail — distinguishing mocked vs. real

For Test C (`test_complete_av_pipeline_on_r1_fixture`) specifically:

- **ArchitectureExtractor is mocked (not partially — both `__init__` and
  `extract`).** The 7 components / 6 connections it returns are canned.
  The test does NOT claim real OCR correctness.
- **Image extraction is REAL.** `spy_extract_image` wraps and calls
  `real_extract_image(self, pdf_bytes, candidate)`, so the PyMuPDF
  `fitz.open → load_page → page.get_images(full=True) → extract_image →
  np.array(PIL.Image)` path runs against the actual fixture PDF bytes,
  not a canned array. The spy records the return `.shape`; the assertion
  that shape has last dim 3 is evidence the real method returned a
  genuine RGB numpy array from the fixture.
- **EvidenceBuilder is REAL.** `spy_build_evidence` records call count
  then delegates to `real_build_evidence`. The verifier receives
  genuine evidence derived from the mocked components.
- **ArchitectureVerifier.verify is REAL.** Only its internal
  `LLMClient.chat_json` call is mocked (unavoidable — no credentials).
  The verifier's prompt-construction logic, response parsing, and
  `VerificationStatus` interpretation all run.

This matches the Phase 1D §4 brief: "do not mock the two defective
integration boundaries themselves."

### 2.4 Test-coverage weaknesses

| # | Weakness | Impact |
|---|---|---|
| W1 | No explicit test for `np_image.ndim == 1` (1-D array) or `np_image.ndim == 3 and shape[2] == 5` (unexpected channels). The code handles these via `raise ValueError`, but the test suite does not assert the skip behaviour on these inputs. | Low — the else-branch is covered by the `(0, 0, 3)` empty-array test only indirectly. |
| W2 | No explicit test for non-`ndarray` return (e.g. `extract_diagram_image → b"bytes"`). The `isinstance(..., np.ndarray)` guard would catch it, but no regression test proves it. | Low — the Phase 1C validation driver would have caught the inverse (ndarray returned to a bytes consumer) and that was the trigger for this remediation. |
| W3 | Independence tests 8-11 use `patch("app.review.agent2_runner.ArchitectureExtractor.__init__", noop_init)`. If a future refactor removes or renames `ArchitectureExtractor`, these tests would silently pass with a different code path. | Low — Phase 1D explicitly forbids refactor. |
| W4 | Unused imports at lines 14 (`import io`) and 21 (`from PIL import Image`). Also `_make_candidate` helper at lines 51-59 is defined but never called in the final test set. These are dead code residues from an earlier draft and do not affect correctness. | Nit — tidy on next edit. |
| W5 | `_mock_components_and_connections()` in Test A is passed via `return_value=_mock_components_and_connections()` (evaluated once at mock setup). For the single-candidate R1 fixture this is fine, but if the fixture ever grew to multiple architecture diagrams per page, the SAME tuple would be returned for each. | Nit — not an immediate problem. |
| W6 | Tests 8-11 depend on "MA runs via a Groq call that pattern-matches `module … alignment` in the system prompt". A future rewording of the MA prompt (e.g. "Capability-to-Objective Alignment") would make `maybe_crashing_chat`'s check miss, and the induced crash would never fire. | Low — Phase 1B's MA prompt wording is itself in a protected file. |
| W7 | No test proves that `pipeline_warnings` in `Agent2AvPayload` gains the "No architecture diagrams were confidently identified" string when the fixture has none. This existed before Phase 1D and remains uncovered. | Pre-existing — out of Phase 1D scope. |

None of W1-W6 constitute a blocker; W7 predates the phase.

---

## 3. Regression results — confirmation

Commands re-executed during this audit:

| Scope | Command | Result |
|---|---|---|
| 11 Phase 1D tests | `pytest tests/test_phase1d_av_defect_regression.py --tb=no -q` | **11 passed, 1 warning in 8.76s** |
| 99 Phase 1B tests | explicit list of 10 review files + R0 snapshot | **99 passed, 1 warning in 6.99s** |
| Full suite | `pytest --tb=no -q` | **4 failed, 482 passed, 1 skipped, 1 warning, 7 errors in 40.77s** |

### 3.1 The 4 full-suite failures — all guard-self-tests

Exact pytest short-summary lines:

```
FAILED tests/snapshots/test_guard_new_file_detection.py::test_approved_new_file_accepted
FAILED tests/snapshots/test_guard_new_file_detection.py::test_excluded_dir_not_flagged
FAILED tests/snapshots/test_guard_new_file_detection.py::test_excluded_pycache_not_flagged
FAILED tests/snapshots/test_guard_new_file_detection.py::test_guard_clean_on_pristine_tree
```

Each of these shells out to `scripts/guard_no_existing_service_edits.py`
and asserts `returncode == 0`. The guard currently returns 1 with
stderr:

```
Guard failed:
  PROTECTED_FILE_CHANGED: backend/app/review/agent2_runner.py
    expected 6cede48fc528b7e43604837cc6fa45d4c53d0dbdad182e836f7a5aedca52025b
    found    f47bfe135231d139391a19a9b0d2721aac5ebe33a69ef87e75ff1fee8fc78448
  UNEXPECTED_FILE_IN_PROTECTED_DIR: backend/tests/test_phase1d_av_defect_regression.py
    …
```

The stderr captured by the guard-self-test assertions contains exactly
these two lines and nothing else. **The failures are a direct and
exclusive consequence of the two intentional Phase 1D changes.** No
third change is contributing.

**Verdict: CONFIRMED.**

### 3.2 The 7 full-suite errors — pre-existing

All seven errors are in `tests/test_component_grouping.py`:

```
ERROR tests/test_component_grouping.py::TestComponentGrouping::test_calculate_group_bbox
ERROR tests/test_component_grouping.py::TestComponentGrouping::test_combined_text_generation
ERROR tests/test_component_grouping.py::TestComponentGrouping::test_multi_line_text_in_shape
ERROR tests/test_component_grouping.py::TestComponentGrouping::test_multiple_shapes_separate_groups
ERROR tests/test_component_grouping.py::TestComponentGrouping::test_ocr_outside_shapes_individual
ERROR tests/test_component_grouping.py::TestComponentGrouping::test_single_shape_multiple_text
ERROR tests/test_component_grouping.py::TestRealWorldScenario::test_complex_diagram_reduction
```

All seven fail at setup because `ArchitectureOCR.__init__` raises
`TesseractNotFoundError` (no tesseract binary on this machine).
Identical set reported in the Phase 1B rebaseline report and the
Phase 1C validation report §10. **Environmental, pre-existing, not
introduced by Phase 1D.**

### 3.3 Existing snapshots — byte-identical

Re-checked during this audit (digests truncated to 16 hex chars):

| File | Digest |
|---|---|
| `documents_upload__multi_page.json` | `67d87ee315961949` |
| `documents_upload__single_page.json` | `9fea3435d112bdb8` |
| `documents_upload__sparse_text.json` | `8e2d990016e3bf48` |
| `literature_analyze__gate2_payload.json` | `ae38bd6da4c7fe6c` |
| `agent1_analyze_pdf__literature_survey.json` | `f1cc6a616c30466c` |
| `agent2_analyze__no_diagrams.json` | `a4b9969e8dbabb1e` |
| `reviews_preview__r0.json` | `49ca621c522f7b53` |

All match the Phase 1B / 1C baselines.

---

## 4. Rebaseline-preparation audit (READ-ONLY)

### 4.1 Observed state

| Manifest file | State |
|---|---|
| `scripts/_protected/protected_files.sha256` | **Unchanged.** Still carries the pre-Phase-1D hash for `backend/app/review/agent2_runner.py`: `6cede48fc528b7e43604837cc6fa45d4c53d0dbdad182e836f7a5aedca52025b`. |
| `scripts/_protected/approved_new_files.txt` | **Unchanged.** Does NOT list `backend/tests/test_phase1d_av_defect_regression.py`. |
| `scripts/_protected/baseline.sig` | **Unchanged.** Still `2c99d8f7e0e2a139a456f733da5a3c5caacce9d0c914ce9d56aee999fbf2ebb9`. |
| `scripts/_protected/aad_regions.json` | **Unchanged.** |
| `scripts/_protected/paths_full.txt` | **Unchanged.** Still lists `backend/app/review/agent2_runner.py` under full protection. |
| `scripts/_protected/forbidden_globs.txt` | **Unchanged.** Still includes `backend/tests/*.py`. |
| `scripts/_protected/scan_excludes.txt` | **Unchanged.** |
| Live SHA-256 of `backend/app/review/agent2_runner.py` | `f47bfe135231d139391a19a9b0d2721aac5ebe33a69ef87e75ff1fee8fc78448`. |

### 4.2 Required modifications to clear the guard (NOT performed)

To re-approve the two intentional changes, the following three edits
(and only these three) need to happen. They are listed here for
transparency and for the user's rebaseline approval turn; no edit is
applied by this audit.

1. **`scripts/_protected/protected_files.sha256`** — change line 19
   from
   ```
   6cede48fc528b7e43604837cc6fa45d4c53d0dbdad182e836f7a5aedca52025b  backend/app/review/agent2_runner.py
   ```
   to
   ```
   f47bfe135231d139391a19a9b0d2721aac5ebe33a69ef87e75ff1fee8fc78448  backend/app/review/agent2_runner.py
   ```
2. **`scripts/_protected/approved_new_files.txt`** — append a new
   section after the Phase 1B regression snapshot entries:
   ```
   # --- Phase 1D additions ---

   # Phase 1D — Agent 2 AV integration defect regression tests.
   backend/tests/test_phase1d_av_defect_regression.py
   ```
3. **`scripts/_protected/baseline.sig`** — replace with the SHA-256 of
   the concatenated bytes of the seven manifest files in the order
   `paths_full.txt, paths_aad.txt, protected_files.sha256,
   aad_regions.json, forbidden_globs.txt, approved_new_files.txt,
   scan_excludes.txt` — which can only be computed after steps 1-2 are
   applied. The approved procedure is to run
   `scripts/compute_protected_baseline.py --force` (Phase 1D did NOT
   invoke it). No other file in the manifest set should change.

### 4.3 Guard configuration — sanity check

- `paths_full.txt` still lists `backend/app/review/agent2_runner.py`
  → correct (the file remains fully protected after the hash is
  bumped).
- `backend/tests/test_phase1d_av_defect_regression.py` should go into
  `approved_new_files.txt`, NOT into `paths_full.txt`
  (matching the Phase 1B pattern where added tests live in
  approved_new_files — see entries for
  `backend/tests/test_review_*.py`).
- No AAD region change is needed — the file is not in
  `aad_regions.json` and should not be added there.
- No `forbidden_globs.txt` change is needed — `backend/tests/*.py`
  still correctly flags unapproved new tests.

### 4.4 Sanity — nothing else has crept in

A read of the repository tree against the current manifest shows
exactly TWO guard violations, both expected. No unrelated protected
file was modified, no additional unapproved file appeared under
`backend/`, `scripts/_protected/`, or anywhere matched by the forbidden
globs. The audit found no evidence of scope creep.

---

## 5. Weaknesses, missing test coverage and unresolved limitations

| # | Category | Description | Severity |
|---|---|---|---|
| L1 | Scope | Guard is red by design; needs the three rebaseline edits in §4.2. | Blocking rebaseline approval. |
| L2 | Code tidy | Unused imports `io` (line 14) and `Image` (line 21) in `test_phase1d_av_defect_regression.py`, and unused helper `_make_candidate` (lines 51-59). | Nit; purely cosmetic. |
| L3 | Coverage | No explicit regression for `ndim == 1` or `shape[2] not in {3, 4}` input shapes. Behaviour is correct (ValueError → skip) but not asserted. | Low. |
| L4 | Coverage | No explicit regression for non-`ndarray` return (e.g. accidental `bytes`). Fix has a `TypeError` guard; no test proves it. | Low. |
| L5 | Env | Real-OCR path not exercised — `tesseract` binary absent on this machine. `ArchitectureExtractor` constructor and `extract` are both mocked in every Phase 1D test. | Environmental; carried over from Phase 1C §7. |
| L6 | Env | Real-LLM path not exercised — no Groq credentials. `LLMClient.chat_json` mocked in every Phase 1D test. | Environmental; carried over from Phase 1C §7. |
| L7 | Pre-existing | The TODO at `backend/app/services/diagram_detection.py:438` — `extract_diagram_image` still returns only the first image on a page, not the one indicated by `candidate.diagram_id`. Multi-diagram pages would analyse only the first one. | Pre-existing — explicitly out of Phase 1D scope (not one of the two confirmed defects). |
| L8 | Pre-existing | Methodology identifier returns only the first alias match (Phase 1C §7). Still latent, still with no impact on current Phase 1B orchestration inputs. | Pre-existing — explicitly out of Phase 1D scope. |
| L9 | Coverage | `pipeline_warnings` field content is not asserted anywhere in Phase 1D tests. | Pre-existing gap. |
| L10 | Test hygiene | Independence tests 8-11 identify the MA LLM call by pattern-matching `"module … alignment"` in the system prompt. A future MA-prompt rewording could silently disable the induced-failure path. | Low. |

None of L1-L4 or L9-L10 blocks the approval beyond the rebaseline step.
L5-L8 are inherited from earlier phases.

---

## 6. Final verdicts

| Audit item | Verdict |
|---|---|
| Defect 1 fix is correct (candidate passed by value, not `.page`) | **PASS** |
| Defect 2 fix is correct (numpy image used directly, no BytesIO) | **PASS** |
| Grayscale normalisation present | **PASS** |
| RGBA normalisation present | **PASS** |
| Empty / None / non-ndarray input handled | **PASS** |
| `DiagramDetector`, section identifiers, AV services untouched | **PASS** |
| 11 Phase 1D tests pass | **PASS** |
| 99 Phase 1B tests pass | **PASS** |
| Agent-2 tests pass (apart from 1 pre-existing Tesseract error in the AV group) | **PASS** |
| Full suite: 4 FAILED attributable **only** to intentional protection changes | **CONFIRMED** |
| Full suite: 7 ERROR attributable to pre-existing env | **CONFIRMED** |
| Existing 7 snapshots byte-identical | **PASS** |
| `baseline.sig` unchanged | **PASS** |
| `protected_files.sha256`, `approved_new_files.txt`, `aad_regions.json` unchanged | **PASS** |
| Audit did NOT recompute any baseline hash | **PASS** |
| Audit did NOT modify any source, test, snapshot, manifest or config | **PASS** |
| Phase 2 NOT started | **PASS** |

**Overall audit verdict: READY FOR REBASELINE APPROVAL.**

The two Phase 1D changes are the only protected-tree mutations observed,
their consequences are fully accounted for, and no unrelated regression
was found. The three rebaseline edits enumerated in §4.2 are the
minimum and exhaustive set of manifest changes required to return the
guard to green.

Stopping after audit. Awaiting user approval of the rebaseline.

---

## 7. Cleanup addendum — W4 dead code removed

**Date:** 2026-12-21 (same session, after audit sign-off).

### 7.1 Scope

Applied the single nit identified in §5 L2 / §2.4 W4: remove unused
imports and helper from `backend/tests/test_phase1d_av_defect_regression.py`.

### 7.2 Exact edits

- Removed `import io` (previously line 14).
- Removed `from PIL import Image` (previously line 21).
- Removed `DiagramCandidate, DiagramDetectionStatus` from the
  `app.schemas.architecture` import (previously line 29) — no longer
  needed once `_make_candidate` was dropped.
- Removed the unused `_make_candidate` helper function (previously
  lines 51-59).

No other test logic was modified. The three test families (defect-1
spy, defect-2 numpy-shape parametric + None + empty-array, Test C
end-to-end, independence 2×2 matrix) are byte-identical to the
pre-cleanup version.

### 7.3 Post-cleanup verification

| Check | Result |
|---|---|
| 11 Phase 1D tests | **11 passed, 1 warning in 8.24s** |
| 99 Phase 1B tests | **99 passed, 1 warning in 6.88s** |
| 7 existing snapshot digests (truncated) | `67d87ee315961949`, `9fea3435d112bdb8`, `8e2d990016e3bf48`, `ae38bd6da4c7fe6c`, `f1cc6a616c30466c`, `a4b9969e8dbabb1e`, `49ca621c522f7b53` — **byte-identical** to Phase 1B / 1C / §3.3 of this audit |
| `backend/app/review/agent2_runner.py` live SHA-256 | `f47bfe135231d139391a19a9b0d2721aac5ebe33a69ef87e75ff1fee8fc78448` — **unchanged** from the post-fix value (cleanup did not touch this file) |
| `backend/tests/test_phase1d_av_defect_regression.py` live SHA-256 | `6cdb0970440b9a49e9c4b907e1d3d607f406f4a0534b4a17693d697301364b26` (was `~` the pre-cleanup value — the file is still unapproved, so the hash change is irrelevant to the guard until rebaseline) |
| Phase 1B test files + `concurrency.py` / `orchestrator.py` / `main.py` / `config.py` / `diagram_detection.py` short digests | All match their Phase 1B-rebaseline values — **unchanged** |
| `scripts/_protected/protected_files.sha256` | **unchanged** |
| `scripts/_protected/approved_new_files.txt` | **unchanged** |
| `scripts/_protected/baseline.sig` | **unchanged** (`2c99d8f7…`) |
| `scripts/_protected/aad_regions.json` | **unchanged** |

### 7.4 Guard re-run — still exactly the two expected violations

```
Guard failed:
  PROTECTED_FILE_CHANGED: backend/app/review/agent2_runner.py
    expected 6cede48fc528b7e43604837cc6fa45d4c53d0dbdad182e836f7a5aedca52025b
    found    f47bfe135231d139391a19a9b0d2721aac5ebe33a69ef87e75ff1fee8fc78448
  UNEXPECTED_FILE_IN_PROTECTED_DIR: backend/tests/test_phase1d_av_defect_regression.py
    This file matches a pattern in forbidden_globs.txt but is not
    listed in paths_full.txt, paths_aad.txt, or approved_new_files.txt.
```

Byte-identical to the pre-cleanup guard output, modulo the live hash of
`agent2_runner.py` (which is unchanged — the `expected` line is still
the pre-fix baseline hash and the `found` line is still `f47bfe13…`).
No third violation appeared.

### 7.5 Diff scope — final

Exactly two file changes in the working tree since Phase 1B / 1C
baseline:

1. **Modified:** `backend/app/review/agent2_runner.py` — the two-defect
   fix (unchanged by the cleanup).
2. **Added:** `backend/tests/test_phase1d_av_defect_regression.py` —
   11 regression tests (content slightly trimmed by this cleanup;
   same test set and assertions).

Plus the pre-existing additions from Phase 1D §1 of this audit:

3. **Added:** `docs/PHASE_1D_REMEDIATION_REPORT.md` — outside the
   forbidden globs, needs no manifest change.
4. **Added:** `docs/PHASE_1D_FINAL_AUDIT.md` (this file) — outside the
   forbidden globs, needs no manifest change.

No application logic changed during cleanup. `DiagramDetector`,
`ArchitectureExtractor`, section identifiers, AV services, Agent 1,
Phase 1B implementation, protection manifests, and existing snapshots
are all untouched.

### 7.6 Residual limitations

Unchanged from §5. The cleanup addressed only **L2 / W4**. **L1**
(rebaseline required), **L3-L10** remain as recorded.

Stopping after cleanup. Still awaiting rebaseline approval.
