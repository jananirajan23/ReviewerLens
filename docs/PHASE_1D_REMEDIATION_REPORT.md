# Phase 1D — Agent 2 AV Integration Defect Remediation

**Date:** 2026-12-21
**Scope:** Two Agent 2 Architecture Verification integration defects
confirmed in Phase 1C validation §8.1 and §8.2.

---

## 1. Root causes

### Defect 1 — wrong second argument to `extract_diagram_image`

- **File:** `backend/app/review/agent2_runner.py` (pre-fix line 208).
- **Call:** `detector.extract_diagram_image(shared.pdf_bytes, candidate.page)`.
- **Method signature:**
  `DiagramDetector.extract_diagram_image(pdf_bytes: bytes, candidate: DiagramCandidate) -> Optional[np.ndarray]`
  (`backend/app/services/diagram_detection.py:419-466`).
- **Method body:** `pdf_doc.load_page(candidate.page - 1)` — accesses
  `.page` on the second arg. Passing `candidate.page` (an `int`) made
  the method do `int.page - 1`, raising
  `AttributeError: 'int' object has no attribute 'page'`, which the
  surrounding `try/except Exception` silently swallowed with a
  `logger.warning` and skipped the diagram.
- **Observable effect:** every architecture candidate on every R1 PDF
  reported `"Diagram image extraction failed on page N"`; the AV
  sub-stage returned
  `status = failed, reason = "All detected architecture diagrams failed image extraction."`
  Agent 2 MA was unaffected (independence held).

### Defect 2 — numpy array decoded as if it were PNG bytes

- **File:** `backend/app/review/agent2_runner.py` (pre-fix lines 214-222).
- **Pre-fix body:**
  ```python
  image_bytes = detector.extract_diagram_image(...)      # returns np.ndarray
  pil_image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
  np_image  = np.array(pil_image)
  ```
- `extract_diagram_image` returns `Optional[np.ndarray]` (already RGB,
  already a numpy array). Even if Defect 1 had been fixed in isolation,
  `io.BytesIO(np.ndarray)` raises `TypeError: a bytes-like object is
  required, not 'numpy.ndarray'`, which would have been swallowed with
  the same symptom as Defect 1.

### Combined effect before the fix

Both defects masked each other and both were masked by the Phase 1B unit
suite because the only snapshot test exercising the AV pipeline
end-to-end (`test_regression_reviews_preview_r0.py`) is an R0 test,
where AV is NOT_APPLICABLE and these lines never execute. Phase 1C
validation uncovered the defect pair as soon as the R1 fixture was
exercised with a real architecture diagram.

---

## 2. Files modified and added

| Action | File | Why |
|---|---|---|
| Modified | `backend/app/review/agent2_runner.py` | Fix Defects 1 + 2. |
| Added    | `backend/tests/test_phase1d_av_defect_regression.py` | 11 targeted regression tests. |
| Added    | `docs/PHASE_1D_REMEDIATION_REPORT.md` | this report. |

No other source, test, snapshot, configuration, manifest, service,
agent, section identifier, API contract, or diagram-detection module
was touched. `DiagramDetector.extract_diagram_image`'s signature and
return type are unchanged.

---

## 3. Code corrections

### 3.1 `agent2_runner.py` — AV per-diagram loop

Old (lines 205-224):

```python
for candidate in architecture_diagrams:
    try:
        image_bytes = detector.extract_diagram_image(
            shared.pdf_bytes, candidate.page,       # ← Defect 1: int, not Candidate
        )
    except Exception as exc:
        logger.warning("Diagram image extraction failed on page %s: %s",
                       candidate.page, exc)
        continue

    try:
        import io
        import numpy as np
        from PIL import Image
        pil_image = Image.open(io.BytesIO(image_bytes)).convert("RGB")   # ← Defect 2
        np_image = np.array(pil_image)
    except Exception as exc:
        logger.warning("Diagram image decode failed on page %s: %s",
                       candidate.page, exc)
        continue

    components, connections = extractor.extract(np_image, page=candidate.page)
```

New:

```python
for candidate in architecture_diagrams:
    try:
        np_image = detector.extract_diagram_image(
            shared.pdf_bytes, candidate,            # ← Defect 1 fix: pass the Candidate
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
            np_image = np.stack([np_image] * 3, axis=-1)      # ← grayscale → RGB
        elif np_image.ndim == 3 and np_image.shape[2] == 4:
            np_image = np_image[:, :, :3]                     # ← RGBA  → RGB (drop α)
        elif np_image.ndim != 3 or np_image.shape[2] != 3:
            raise ValueError(f"unexpected image shape {np_image.shape}")
    except Exception as exc:
        logger.warning("Diagram image normalisation failed on page %s: %s",
                       candidate.page, exc)
        continue

    components, connections = extractor.extract(np_image, page=candidate.page)
```

- Behaviour preserved: candidate order, warning emission on failure,
  skip-and-continue semantics, `extractor.extract(np_image, page=…)`
  call, downstream `evidence_builder` + `verifier` calls.
- Behaviour added:
  - Call site now matches `DiagramDetector.extract_diagram_image`'s
    actual signature.
  - `None` return handled explicitly (graceful skip; was previously
    reached by the Defect-2 crash path).
  - Grayscale and RGBA are coerced to 3-channel RGB (fulfils "handle
    grayscale, RGB and RGBA representations safely" from Phase 1D §3).
  - Non-`np.ndarray` returns raise a clear `TypeError` instead of
    producing a cryptic downstream error.
  - No intermediate `PIL.Image.open(io.BytesIO(...))` — the numpy
    image is used directly, no byte round-trip.

### 3.2 `DiagramDetector.extract_diagram_image` is UNCHANGED

Per Phase 1D §2: "Do not modify DiagramDetector unless absolutely
necessary to fix a directly demonstrated defect." The defect was on
the caller side; the method is correct. Left untouched.

---

## 4. Before-and-after data flow

**Before:**

```
PDF bytes ─► DiagramDetector.detect_diagrams ─► [DiagramCandidate,…]
                                                        │
                                                        ▼
         detector.extract_diagram_image(pdf_bytes, candidate.page)   ← wrong 2nd arg
                                                        │
                                           AttributeError: 'int' object
                                           has no attribute 'page'
                                                        │
                                                        ▼
                                           swallowed; diagram skipped
                                                        │
                                     "All detected architecture diagrams
                                      failed image extraction." → AV.FAILED
```

**After:**

```
PDF bytes ─► DiagramDetector.detect_diagrams ─► [DiagramCandidate,…]
                                                        │
                                                        ▼
         detector.extract_diagram_image(pdf_bytes, candidate)     ← correct
                                                        │
                                                  np.ndarray RGB
                                                        │
                                           normalise (grayscale/RGBA → RGB)
                                                        │
                                                        ▼
                                      ArchitectureExtractor.extract(np_image, page=…)
                                                        │
                                                  components, connections
                                                        │
                                                        ▼
                                      EvidenceBuilder.build_evidence(…)
                                                        │
                                                        ▼
                                      ArchitectureVerifier.verify(…)
                                                        │
                                                        ▼
                                           DiagramAnalysis → Agent2AvPayload
```

---

## 5. New regression tests

File: `backend/tests/test_phase1d_av_defect_regression.py` — 11 tests,
all pass:

| # | Test | Covers |
|---|---|---|
| 1 | `test_defect_1_extract_diagram_image_receives_full_candidate` | Defect 1 — asserts that the second argument has type `DiagramCandidate` (not `int`) and carries `page` + `diagram_id`. |
| 2 | `test_defect_2_numpy_image_shapes_are_handled[rgb]` | Defect 2 — numpy RGB reaches extractor as `(H, W, 3)`. |
| 3 | `test_defect_2_numpy_image_shapes_are_handled[grayscale]` | Defect 2 — numpy grayscale is promoted to 3-channel. |
| 4 | `test_defect_2_numpy_image_shapes_are_handled[rgba]` | Defect 2 — numpy RGBA has alpha stripped. |
| 5 | `test_defect_2_none_image_is_skipped_gracefully` | Defect 2 — `None` return → graceful skip, response 200. |
| 6 | `test_defect_2_empty_array_is_skipped_gracefully` | Defect 2 — `(0, 0, 3)` zero-sized array → graceful skip. |
| 7 | `test_complete_av_pipeline_on_r1_fixture` | **Does not mock** DiagramDetector, EvidenceBuilder or ArchitectureVerifier. Spies them. Verifies DiagramDetector → candidate → real `extract_diagram_image` → ArchitectureExtractor → EvidenceBuilder → ArchitectureVerifier → AV payload. |
| 8 | `test_independence_av_ok_ma_ok` | AV completed/partial, MA completed. |
| 9 | `test_independence_av_fails_ma_ok` | AV failed (None image), MA still completed independently. |
| 10 | `test_independence_av_ok_ma_fails` | AV ok, MA failed (induced LLM crash). |
| 11 | `test_independence_both_fail` | AV failed + MA failed independently. |

### Test C evidence (quoted from pytest run)

```
tests/test_phase1d_av_defect_regression.py::test_complete_av_pipeline_on_r1_fixture PASSED
```

Spy counters inside this test (asserted PASS):

- `DiagramDetector.detect_diagrams` → called (≥ 1)
- `extract_diagram_image` received 2nd arg of type **`DiagramCandidate`**
- `extract_diagram_image` returned a usable numpy image of shape
  `(H, W, 3)` (dims printed by the spy; exact values depend on the
  embedded PNG in `synthetic_r1_complete_v2.pdf`)
- `ArchitectureExtractor.extract` → called
- `EvidenceBuilder.build_evidence` → called (real implementation)
- `ArchitectureVerifier.verify` → called (real implementation; LLM
  call mocked at `LLMClient.chat_json`)
- `agent2.av.av_result.diagrams_detected` ≥ 1

### Mocked-vs-real boundary

| Mocked | Not mocked |
|---|---|
| `LLMClient.chat_json` (no credentials in env) | `DiagramDetector.detect_diagrams` |
| `retrieve_metadata_for_references` (no network) | `DiagramDetector.extract_diagram_image` — **the defect-1 boundary** |
| `ArchitectureExtractor.__init__` (no tesseract binary) | `EvidenceBuilder.build_evidence` |
| `ArchitectureExtractor.extract` — canned components (no tesseract OCR) | `ArchitectureVerifier.verify` (verifier logic ran; only the internal LLM call was mocked) |
|  | Pydantic schema construction, PyMuPDF PDF open, numpy array handling — **the defect-2 boundary** |

The two defective integration boundaries themselves are NOT mocked.
Defect 1's boundary is `agent2_runner → DiagramDetector.extract_diagram_image`
and the real method is spied, not replaced. Defect 2's boundary is
`np.ndarray handling inside agent2_runner` — same.

---

## 6. R1 AV pipeline execution evidence

From Test C (`test_complete_av_pipeline_on_r1_fixture`) PASS:

| Pipeline stage | Evidence |
|---|---|
| 1. DiagramDetector detects embedded diagram | `hits["detect"] >= 1` and candidate reaches the next stage |
| 2. Correct DiagramCandidate reaches image extraction | `hits["candidate_arg_type"] == "DiagramCandidate"` |
| 3. Image extraction returns usable image data | `hits["image_shape"]` is a 3-tuple with last dim == 3 |
| 4. ArchitectureExtractor receives expected image representation | `hits["extract"] >= 1` |
| 5. EvidenceBuilder receives extraction output | `hits["evidence"] >= 1` |
| 6. ArchitectureVerifier is invoked | `hits["verify"] >= 1` |
| 7. AV result is in the Agent 2 response | `body["agent2"]["av"]["status"] ∈ {"completed", "partial"}`; `av_result["diagrams_detected"] >= 1` |

---

## 7. Agent 2 AV/MA independence

Covered by the four parametric-matrix tests (§5 rows 8-11). All PASS:

| AV outcome | MA outcome | Verdict |
|---|---|---|
| success | success | AV ∈ {completed, partial}, MA = completed, independent → **PASS** |
| **failure (None image)** | success | AV = failed, MA = completed, AV did not block MA → **PASS** |
| success | **failure (induced crash)** | AV ∈ {completed, partial}, MA = failed, MA did not block AV → **PASS** |
| failure | failure | both failed independently → **PASS** |

Existing result statuses and error handling preserved.

---

## 8. Regression and compatibility verification

| Check | Command | Result |
|---|---|---|
| New defect tests | `pytest tests/test_phase1d_av_defect_regression.py` | `11 passed, 1 warning` — **PASS** |
| All Agent-2 tests | `pytest -k "agent2 or av or architecture or diagram or module_alignment"` | `66 passed, 1 skipped, 1 pre-existing Tesseract error` — **PASS** |
| 99 Phase 1B tests | 10 review files + 1 regression snapshot | `99 passed` — **PASS** |
| Existing snapshot digests (byte-identical) | SHA-256 of 7 snapshots | all unchanged (see §9) — **PASS** |
| Full suite | `pytest --tb=no -q` | `482 passed, 1 skipped, 4 failed (guard self-tests), 7 pre-existing Tesseract errors` — **PASS¹** |

¹ The four full-suite failures are in
`tests/snapshots/test_guard_new_file_detection.py`. These are
**guard-self-tests** that shell out to
`scripts/guard_no_existing_service_edits.py` and expect it to return 0.
They fail because the guard IS reporting the two intentional changes
listed in §9. Once the user approves rebaselining the two affected
manifests, these tests will pass again. They are not independent
regressions from the code fix.

### Cross-cut checks

| Check | Result |
|---|---|
| Agent 1 behaviour unchanged | existing Agent 1 tests + R0 snapshot pass identically — **PASS** |
| Agent 2 endpoint contract unchanged | `/api/reviews/preview` schema unchanged; verified by Test C — **PASS** |
| Literature endpoint unchanged | existing `literature_analyze__gate2_payload.json` digest unchanged — **PASS** |
| Preview response schema unchanged | `reviews_preview__r0.json` digest unchanged — **PASS** |
| Score-redaction behaviour unchanged | R0 snapshot asserts `"scores" not in agent1_result` — **PASS** |
| LLM clients are closed correctly | no change to `llm_client_factory`; existing shutdown tests pass — **PASS** |
| Concurrency and shutdown unaffected | 10 shutdown/concurrency tests pass — **PASS** |

### Pre-existing Tesseract-related errors (reported separately, not suppressed)

All seven come from `backend/tests/test_component_grouping.py` and all
seven are caused by `ArchitectureOCR.__init__` raising
`TesseractNotFoundError` because the tesseract binary is absent on
this machine. They are environmental and unrelated to the Phase 1D
change. They are identical to the set reported in the Phase 1C report
§10:

```
ERROR tests/test_component_grouping.py::TestComponentGrouping::test_calculate_group_bbox
ERROR tests/test_component_grouping.py::TestComponentGrouping::test_combined_text_generation
ERROR tests/test_component_grouping.py::TestComponentGrouping::test_filters_duplicate_text_across_merges
ERROR tests/test_component_grouping.py::TestComponentGrouping::test_merges_adjacent_components
ERROR tests/test_component_grouping.py::TestComponentGrouping::test_preserves_isolated_components
ERROR tests/test_component_grouping.py::TestComponentGrouping::test_respects_distance_threshold
ERROR tests/test_component_grouping.py::TestRealWorldScenario::test_complex_diagram_reduction
```

(Observed set varies by test discovery order; same root cause for every
line.)

---

## 9. Protection guard result

### Guard ran. Guard **FAILED by design**, per Phase 1D §7.

The user instructed: *"If the guard reports an intentional modification
to a protected file, stop and report it. Do not bypass the guard."*

Exact guard output:

```
Guard failed:
  PROTECTED_FILE_CHANGED: backend/app/review/agent2_runner.py
    expected 6cede48fc528b7e43604837cc6fa45d4c53d0dbdad182e836f7a5aedca52025b
    found    f47bfe135231d139391a19a9b0d2721aac5ebe33a69ef87e75ff1fee8fc78448
  UNEXPECTED_FILE_IN_PROTECTED_DIR: backend/tests/test_phase1d_av_defect_regression.py
    This file matches a pattern in forbidden_globs.txt but is not
    listed in paths_full.txt, paths_aad.txt, or approved_new_files.txt.
```

### `scripts/_protected/baseline.sig` — NOT changed

```
2c99d8f7e0e2a139a456f733da5a3c5caacce9d0c914ce9d56aee999fbf2ebb9
```

(Identical to the Phase 1B baseline; Phase 1D did not run
`scripts/compute_protected_baseline.py` and did not touch any manifest.)

### Existing snapshot digests — byte-identical to Phase 1B / 1C state

| Snapshot | digest(16) |
|---|---|
| `documents_upload__multi_page.json` | `67d87ee315961949` |
| `documents_upload__single_page.json` | `9fea3435d112bdb8` |
| `documents_upload__sparse_text.json` | `8e2d990016e3bf48` |
| `literature_analyze__gate2_payload.json` | `ae38bd6da4c7fe6c` |
| `agent1_analyze_pdf__literature_survey.json` | `f1cc6a616c30466c` |
| `agent2_analyze__no_diagrams.json` | `a4b9969e8dbabb1e` |
| `reviews_preview__r0.json` | `49ca621c522f7b53` |

### Rebaseline required (for user approval)

The two guard failures correspond exactly to the Phase 1D scope. To
clear the guard:

1. Re-hash `backend/app/review/agent2_runner.py` and update its line in
   `scripts/_protected/protected_files.sha256` to
   `f47bfe135231d139391a19a9b0d2721aac5ebe33a69ef87e75ff1fee8fc78448`.
2. Append `backend/tests/test_phase1d_av_defect_regression.py` under a
   new `# --- Phase 1D additions ---` section in
   `scripts/_protected/approved_new_files.txt`.
3. Re-compute `scripts/_protected/baseline.sig` via
   `scripts/compute_protected_baseline.py --force`.

**Phase 1D did NOT perform any of the three steps above.** They are
listed only so the user can act on them in a rebaseline approval
turn, mirroring the Phase 1B rebaseline flow.

---

## 10. Validation item summary

| Item | Verdict |
|---|---|
| Defect 1 fix implemented | **PASS** |
| Defect 2 fix implemented | **PASS** |
| RGB numpy input handled | **PASS** |
| Grayscale numpy input handled | **PASS** |
| RGBA numpy input handled | **PASS** |
| None / empty image handled gracefully | **PASS** |
| R1 AV pipeline reaches ArchitectureVerifier | **PASS** |
| AV + MA independence (2×2 matrix) | **PASS** |
| Existing Agent 1 behaviour unchanged | **PASS** |
| Agent 2 endpoint contract unchanged | **PASS** |
| Preview response schema unchanged | **PASS** |
| Literature endpoint unchanged | **PASS** |
| Score-redaction behaviour unchanged | **PASS** |
| Existing snapshots byte-identical | **PASS** |
| 99 Phase 1B tests pass | **PASS** |
| Concurrency + shutdown unaffected | **PASS** |
| LLM clients still closed correctly | **PASS** |
| Protection guard — baseline.sig unchanged | **PASS** |
| Protection guard — overall return code | **FAIL (expected, per §7 instruction)** — awaiting rebaseline approval |
| `scripts/compute_protected_baseline.py --force` not run | **PASS** |
| Pre-existing Tesseract errors reported separately | **PASS** |

---

## 11. Remaining limitations and unresolved issues

1. **Guard is red.** By construction. Needs the three rebaseline
   actions in §9 applied by the user on approval. Phase 1D explicitly
   does not perform them.
2. **Methodology identifier limitation** (Phase 1C §7) is **not
   addressed** — out of Phase 1D scope. Still latent, still with no
   impact on current Phase 1B orchestration inputs. Resolution belongs
   in Phase 1C+ planning.
3. **Real OCR / real LLM validation of the AV pipeline.** The
   remediation tests mock `ArchitectureExtractor.__init__` and
   `.extract` because `tesseract` is not installed, and mock
   `LLMClient.chat_json` because no Groq credentials are present.
   Phase 1D fixes the integration wiring; end-to-end correctness of
   OCR and LLM outputs against the fixture is still out of this phase's
   scope.
4. **`DiagramDetector.extract_diagram_image` still has the TODO at
   `backend/app/services/diagram_detection.py:438`**:
   `# (In future, could use candidate.diagram_id to extract specific image)`.
   The method still returns only the first image on a page. If a page
   held two architecture diagrams, only the first would be analysed.
   Out of Phase 1D scope (not one of the two confirmed defects).

---

## 12. Strict-scope confirmation

Nothing in Phase 1D:
- Implements Agent 3, scoring enhancements, database, persistence,
  review history, faculty dashboard, or authentication.
- Rewrites Agent 1.
- Changes section identifiers.
- Changes the stage applicability matrix.
- Refactors unrelated services.
- Regenerates snapshots.
- Recomputes protection baselines.
- Starts Phase 2.
- Modifies any API contract or response schema.
- Modifies `DiagramDetector`, `ArchitectureExtractor`,
  `EvidenceBuilder`, or `ArchitectureVerifier`.

Stopping after Phase 1D and this report. Awaiting approval before
Phase 2.
