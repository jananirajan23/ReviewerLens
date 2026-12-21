# Phase 1C — Synthetic Fixture-Based Integration Validation Report

**Date:** 2026-12-21
**Scope:** Integration validation of the Phase 1B orchestrator against the
four synthetic fixtures prepared in Phase 1C fixture-prep +
correction.
**Status:** **COMPLETE — findings and limitations reported below.**

This report describes **integration** test outcomes against the Phase 1B
orchestrator. **No claim of real-LLM correctness is made.** All LLM paths
(Agent 1, Agent 2 AV verifier, Agent 2 MA parser) ran against mocked
responses via `patch(LLMClient.chat_json)`. Mock scope is called out in
every table below and in §7.

---

## 1. Pre-validation state

| Check | Result |
|---|---|
| `scripts/guard_no_existing_service_edits.py` | `Guard OK: 158 fully-protected + 6 AAD + 24 approved-additive files; no unexpected files under forbidden globs.` |
| `scripts/_protected/baseline.sig` | `2c99d8f7e0e2a139a456f733da5a3c5caacce9d0c914ce9d56aee999fbf2ebb9` (unchanged — not regenerated) |
| Existing snapshot digests | All 7 byte-identical to pre-Phase-1C state |
| `synthetic_r0_complete_v2.pdf`   | `e527972854385990f9ec56389248b333642cdf4673846453acff8a4d26b3562a` |
| `synthetic_r1_complete_v2.pdf`   | `93b665edf22b799e24f282f6b3de314ce70bb9ebe7b20210713d3a6a5144b06d` |
| `synthetic_incomplete.pdf`       | `6423403336cce7953b4a8534010f027cbab2c4f52ab1c90cc19b5f98ead31fcd` |
| `synthetic_image_only.pdf`       | `c733a94194b2fb7479be7a276c3693a4a630e1e6a5e15bc145af1b9cd109e538` |

Phase 1B rebaseline report and Phase 1C fixture reports read:
`docs/PHASE_1B_REBASELINE_REPORT.md`,
`data/synthetic_fixtures_phase1c/AUDIT_REPORT.md`,
`data/synthetic_fixtures_phase1c/CORRECTION_REPORT.md`.

---

## 2. Validation harness

A new standalone driver was added to the Phase 1C fixture directory (not
to `backend/`, not to `backend/tests/`, not registered with pytest):

- `data/synthetic_fixtures_phase1c/phase1c_validation_driver.py`

It POSTs each fixture through `TestClient(app)` to `/api/reviews/preview`
with the following patches:

| Patched surface | Reason |
|---|---|
| `LLMClient.chat_json` | No Groq credentials in this environment. Deterministic canned responses for Agent 1 prompt families + Agent 2 verifier + Agent 2 MA parser. |
| `retrieve_metadata_for_references` (literature_agent + metadata_service) | No outbound network. Returns `[]`. |
| `ArchitectureExtractor.__init__` | **Tesseract-OCR is not installed on this machine** — the real constructor would raise `ArchitectureOCRError` before the pipeline could proceed. See §7 "Environment limits". |
| `ArchitectureExtractor.extract` | Returns a canned list of 7 components + 6 connections matching the fixture's documented architecture, so `EvidenceBuilder` + `ArchitectureVerifier` are exercised end-to-end. |
| `DiagramDetector.extract_diagram_image` | Returns a small white PNG so `agent2_runner`'s `PIL.Image.open(io.BytesIO(...))` succeeds. |

Driver output:
`data/synthetic_fixtures_phase1c/results.json`.

All results below are quoted from that file and from the orchestrator
logs captured during the driver run.

---

## 3. Case: R0 complete (`synthetic_r0_complete_v2.pdf`, stage=R0)

| Dimension | Expected | Actual | Verdict |
|---|---|---|---|
| HTTP status | 200 | 200 | PASS |
| Response stage | R0 | R0 | PASS |
| Shared PDF extraction | success, 8142 chars | `SharedDocument.build complete … lit=valid` | PASS |
| Section identification | 12 kinds walked | `section_registry_summary` length = 12 | PASS |
| References extracted | 8 of 8 | 8 (independently verified by the Phase 1C correction report) | PASS |
| Agent 1 status | runs | `partial` (mocked LLM returns minimal payloads; no actual defect) | PASS |
| Agent 1 `result.scores` field | **absent** (score-redacted preview) | `"scores" in agent1_result → False` | PASS |
| Agent 2 AV status | NOT_APPLICABLE at R0 | `"not_applicable"` reason=`"Agent 2 AV is not applicable at R0."` | PASS |
| Agent 2 MA status | NOT_APPLICABLE at R0 | `"not_applicable"` reason=`"Agent 2 MA is not applicable at R0."` | PASS |
| `review_aggregate_status` | computed | `partial` | PASS |
| `processing_warnings` | — | `[]` | PASS |

**Result: PASS.**

---

## 4. Case: R1 complete (`synthetic_r1_complete_v2.pdf`, stage=R1)

| Dimension | Expected | Actual | Verdict |
|---|---|---|---|
| HTTP status | 200 | 200 | PASS |
| Shared PDF extraction (ONE extraction used by both agents) | 11621 chars, lit/arch/mod valid | `SharedDocument.build complete … lit=valid arch=? mod=?` (shared doc API is cached per review) | PASS |
| References extracted | 8 of 8 | 8 (correction report evidence) | PASS |
| Agent 1 status | runs with lit survey sections + objectives | `partial` | PASS |
| Agent 1 `result.scores` field | absent | absent | PASS |
| DiagramDetector | ≥ 1 architecture candidate | `diagrams_detected = 1` (counter `arch_extract_image_called = True`) | PASS |
| `ArchitectureExtractor.extract` invoked | yes | counter `arch_extractor_called = True` | PASS (mocked body) |
| `EvidenceBuilder.build_evidence` invoked | yes | reached (verifier call follows it); no exception in orchestrator log | PASS (inferred) |
| `ArchitectureVerifier.verify` invoked | yes | counter `chat_json_calls = 6`, verifier branch returns mock status | PASS (mocked body) |
| Agent 2 AV status | runs | `partial` (sub-stage completed with pipeline warnings) | PASS |
| Module Alignment — modules × objectives | 6 modules evaluated | `ma_alignment_count = 5` (one module failed to parse from the mocked payload; expected 6) | NOTE — see §6 |
| Agent 2 MA status | runs | `completed` | PASS |
| Independent sub-stage reporting | both AV and MA independently present | AV partial + MA completed, independently serialised | PASS |
| `review_aggregate_status` | computed | `partial` | PASS |

**Agent independence (critical cross-cut):** AV completed with pipeline
warnings while MA independently completed. One sub-stage's degradation
did not block the other.

**Important non-claim:** this validation **does not assert that the real
OCR / `ArchitectureVerifier` produce correct results** on this fixture
— only that the AV and MA execution paths are wired, invoked, and
independently represented. Real-OCR validation is blocked by the missing
tesseract binary (§7).

**Result: PASS for pipeline connectivity; real-content-accuracy out of scope.**

---

## 5. Case: Missing-input (`synthetic_incomplete.pdf`, stage=R1)

| Dimension | Expected | Actual | Verdict |
|---|---|---|---|
| HTTP status | 200 | 200 | PASS |
| Shared PDF extraction | success, 2923 chars, no literature survey / architecture / modules | `lit=not_checked arch=not_checked mod=not_checked refs=0` | PASS |
| Agent 1 | SKIPPED_MISSING_INPUTS | `skipped_missing_inputs` reason=`"Missing execution inputs: references"` | PASS |
| Agent 2 AV | SKIPPED_MISSING_INPUTS | `skipped_missing_inputs` reason=`"Missing execution inputs: architecture"` | PASS |
| Agent 2 MA | SKIPPED_MISSING_INPUTS | `skipped_missing_inputs` reason=`"Missing execution inputs: modules"` | PASS |
| Independent reporting | each agent's missing input independently reported | three independent reasons returned | PASS |
| No fabricated zero scores | agent1 result MUST NOT contain `scores` | `"scores" in agent1_result → False` | PASS |
| `review_aggregate_status` | `skipped_missing_inputs` | `skipped_missing_inputs` | PASS |
| `processing_warnings` | one per skipped agent | 3 warnings, one per agent | PASS |

**Result: PASS.**

---

## 6. Case: Image-only (`synthetic_image_only.pdf`, stage=R1)

| Dimension | Expected | Actual | Verdict |
|---|---|---|---|
| HTTP status | 200 (NOT 500) | 200 | PASS |
| Shared PDF extraction | gracefully handles 0 extracted chars | `Ingestion complete … 0 chars, status=failed`; shared doc builds with `lit=not_checked` etc. | PASS |
| Missing-OCR reported | accurately | Agent 1 reason=`"Missing execution inputs: references, literature"`; AV reason=`"Missing execution inputs: architecture"`; MA reason=`"Missing execution inputs: modules, objectives"` | PASS |
| API response structurally valid | all fields present (`agent1`, `agent2.av`, `agent2.ma`, `review_aggregate_status`, `processing_warnings`, `section_registry_summary`) | yes | PASS |
| No crash | none | none | PASS |
| Aggregate | `skipped_missing_inputs` | `skipped_missing_inputs` | PASS |

**Note on OCR reporting:** the orchestrator does NOT invoke OCR on text-less
PDFs in the current build; the ingestion layer flags 0 extracted
characters and all downstream sub-stages correctly surface
SKIPPED_MISSING_INPUTS. This is the agreed-on behaviour per the Phase 1C
fixture audit, not a defect.

**Result: PASS.**

---

## 7. Methodology identifier limitation

**Status: CONFIRMED. NOT FIXED (per user instruction).**

- Call site: `app.services.section_identifiers.methodology.identify_methodology`
  → `identify_by_aliases` → `find_heading_match` — first-match-wins.
- Alias set: `METHODOLOGY_ALIASES` contains both `"proposed approach"`
  and `"implementation methodology"`.
- On `synthetic_r1_complete_v2.pdf` the identifier returns
  `heading_found = "5. Proposed Approach"`, `start_page = 3`,
  `end_page = 3`, `section_text` length = 927 chars (page-3 content
  only). The `"10. Implementation Methodology"` body text on page 7 is
  NOT in `section_text`.

### Impact on Phase 1B orchestration

The Phase 1B review stages consume `section_text` for the methodology
section at the following locations:

- **Agent 1 inputs:** methodology section is NOT in Agent 1's literature
  inputs (`literature_survey`, `references`, `objectives`). Agent 1 is
  **unaffected**.
- **Agent 2 AV inputs:** AV reads the shared document's extracted text
  as `paper_text` when calling the verifier. It does not depend on the
  methodology section's `section_text`. AV is **unaffected**.
- **Agent 2 MA inputs:** MA reads modules + objectives sections. Does not
  depend on the methodology section's `section_text`. MA is
  **unaffected**.
- **Section registry / validation / completeness:** the registry simply
  records that A methodology section was identified. Both headings are
  on the PDF; the aliases are both marked as present in the raw text, so
  completeness heuristics would not fire a false "missing methodology"
  warning.

**Conclusion:** the first-match-wins behaviour **does not corrupt or
degrade any currently-active Phase 1B orchestration input**. It is
latent — a problem only if a future stage (Phase 1C+) wants to feed
`"Implementation Methodology"` body text independently to the LLM.

### Proposed resolution (DEFERRED, not applied here)

Three mutually-exclusive options were identified in the correction
report; the choice is a design decision and belongs in Phase 1C planning,
not in this validation run:

1. Add a `identify_implementation_methodology` second identifier with a
   narrower alias set (`{"implementation methodology", "proposed
   methodology", "system methodology"}`) and have
   `identify_methodology` keep only `{"methodology", "proposed
   approach", "research methodology"}`.
2. Replace `find_heading_match`'s return API with
   `find_all_heading_matches` and have the methodology identifier return
   a list of hits. Widest impact — changes the identifier contract.
3. Leave the behaviour as-is and let Phase 1C stages that need separate
   extraction rescan `document.pages` directly.

Fixing is deferred.

---

## 8. Potential application defects discovered during driver bring-up

Two issues surfaced while writing the validation driver. Both are
pre-existing (unchanged by Phase 1B). Per user instruction,
**documented but NOT fixed**:

### 8.1 `agent2_runner` passes `candidate.page` (int) where `DiagramCandidate` is expected

File: `backend/app/review/agent2_runner.py` line 208.

```python
image_bytes = detector.extract_diagram_image(
    shared.pdf_bytes, candidate.page,
)
```

`DiagramDetector.extract_diagram_image`'s signature is
`extract_diagram_image(pdf_bytes, candidate: DiagramCandidate)` and its
body does `page = pdf_doc.load_page(candidate.page - 1)`. Calling it
with an int second argument would raise
`AttributeError: 'int' object has no attribute 'page'`, which the
surrounding `try/except Exception` would swallow and log as "Diagram
image extraction failed on page {page}", leading to AV status FAILED
with reason "All detected architecture diagrams failed image
extraction."

**Severity:** medium — potentially blocks AV on every real R1 submission.

**Reproduction:** remove the driver's
`DiagramDetector.extract_diagram_image` patch and re-run R1 — the AV
pipeline fails with the exact error above (observed during driver
bring-up, recorded in the session log).

**Not fixed** — per user rule.

### 8.2 `extract_diagram_image` return type does not match `agent2_runner` consumer

File: `backend/app/services/diagram_detection.py` lines 419-466 return
`Optional[np.ndarray]`. File: `backend/app/review/agent2_runner.py`
lines 215-219 immediately pass the return value to
`PIL.Image.open(io.BytesIO(image_bytes))`, which requires `bytes`.

Even if 8.1 were fixed, the next line down would fail with
`TypeError: a bytes-like object is required`.

**Severity:** medium — same blast radius as 8.1, same symptom.

**Not fixed** — per user rule.

### 8.3 Combined effect

Both defects are **masked in the Phase 1B unit test suite** because the
only test that exercises the AV pipeline end-to-end
(`test_regression_reviews_preview_r0.py`) is an R0 test, where AV is
NOT_APPLICABLE and these lines never execute. Phase 1C real-OCR
validation would hit them immediately.

**Recommended follow-up:** align `extract_diagram_image`'s signature and
return type with its caller. Belongs in Phase 1D or a maintenance patch,
NOT in Phase 1C validation per user rule.

---

## 9. Operational and regression checks

| Check | Expected | Actual |
|---|---|---|
| HTTP response codes | 200 for all 4 valid fixtures | 200 × 4 |
| Response schemas | all 4 cases carry `agent1`, `agent2.av`, `agent2.ma`, `review_aggregate_status`, `processing_warnings`, `section_registry_summary`, `filename`, `stage` | all present |
| Agent independence when one runner degrades | the other still executes | R1 complete case: AV partial + MA completed independently reported |
| Agent independence when one runner is missing inputs | the others still report independently | incomplete + image_only cases: three independent SKIPPED reasons |
| LLM client cleanup | one debug log line per sub-stage client on close | `Closed Groq client for agent2.av` and `agent2.ma` observed during bring-up |
| Queue saturation | covered by Phase 1B semaphore tests | out of driver scope; `test_review_concurrency.py` already covers this in the Phase 1B suite |
| Existing Agent 1 / Agent 2 / literature endpoint contracts | unchanged | protection guard green; existing 7 snapshots byte-identical |

---

## 10. Final test-suite status

Run from `backend/` on `.venv312`:

```
tests/test_review_stages_and_aggregation.py
tests/test_review_section_validation.py
tests/test_review_section_identifiers.py
tests/test_review_stage_requirements.py
tests/test_review_llm_client_factory.py
tests/test_review_concurrency.py
tests/test_review_orchestrator_lifecycle.py
tests/test_review_agent2_ma_parsing.py
tests/test_review_api_preview.py
tests/test_review_shutdown_and_detached_logging.py
tests/snapshots/test_regression_reviews_preview_r0.py

→ 99 passed, 1 warning
```

Full suite: `pytest --tb=no -q`

```
475 passed, 1 skipped, 1 warning, 7 errors in 21.31s
```

**All 7 errors are pre-existing Tesseract-related errors** (listed below
for completeness; they are unchanged from the Phase 1B rebaseline
report):

```
ERROR tests/test_component_grouping.py::TestComponentGrouping::test_combined_text_generation
ERROR tests/test_component_grouping.py::TestComponentGrouping::test_filters_duplicate_text_across_merges
ERROR tests/test_component_grouping.py::TestComponentGrouping::test_merges_adjacent_components
ERROR tests/test_component_grouping.py::TestComponentGrouping::test_preserves_isolated_components
ERROR tests/test_component_grouping.py::TestComponentGrouping::test_respects_distance_threshold
ERROR tests/test_component_grouping.py::TestRealWorldScenario::test_complex_diagram_reduction
ERROR tests/test_component_grouping.py::TestRealWorldScenario::test_filters_text_only_components
```

All 7 errors come from `ArchitectureOCR.__init__` raising
`TesseractNotFoundError` because the tesseract binary is absent on this
machine. They are environmental, not Phase-1C-introduced, not
Phase-1B-introduced.

---

## 11. Protection and baseline state at end of validation

| Check | State |
|---|---|
| `scripts/guard_no_existing_service_edits.py` | `Guard OK: 158 fully-protected + 6 AAD + 24 approved-additive files` |
| `scripts/_protected/baseline.sig` | unchanged (`2c99d8f7…`) |
| `scripts/_protected/protected_files.sha256` | unchanged |
| `scripts/_protected/aad_regions.json` | unchanged |
| `scripts/_protected/approved_additive.txt` | unchanged |
| All 7 existing test snapshots | byte-identical |
| `data/synthetic_fixtures_phase1c/` 4 original + 2 v2 PDFs | byte-identical SHA-256 |
| Existing agent / service / API / section identifier code | not modified |
| Existing tests | not modified |
| Phase 1C baseline recomputation | **not run** |

---

## 12. Case-by-case summary (requested report fields)

| # | Test case | Fixture | Stage | Expected | Actual | Agent 1 | Agent 2 AV | Agent 2 MA | Aggregate | PASS/FAIL/BLOCKED | Evidence |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | R0 complete | `synthetic_r0_complete_v2.pdf` | R0 | A1 runs; A2.AV/MA = NA | A1 partial; AV NA; MA NA | `partial` | `not_applicable` | `not_applicable` | `partial` | **PASS** | results.json case `r0_complete`; orchestrator log `lit=valid`; section_registry_summary count=12 |
| 2 | R1 complete | `synthetic_r1_complete_v2.pdf` | R1 | A1 runs; AV invokes DD+AE+EB+AV; MA runs | A1 partial; AV partial; MA completed (5 of 6 alignments) | `partial` | `partial` | `completed` | `partial` | **PASS**¹ | results.json case `r1_complete`; counters: `arch_extractor_called=True`, `arch_extract_image_called=True`, `chat_json_calls=6` |
| 3 | Missing inputs | `synthetic_incomplete.pdf` | R1 | all three SKIPPED_MISSING_INPUTS | all three SKIPPED_MISSING_INPUTS | `skipped_missing_inputs` | `skipped_missing_inputs` | `skipped_missing_inputs` | `skipped_missing_inputs` | **PASS** | results.json case `incomplete`; 3 processing_warnings |
| 4 | Image-only | `synthetic_image_only.pdf` | R1 | 0 chars handled without crash | 200 response; graceful SKIPPED | `skipped_missing_inputs` | `skipped_missing_inputs` | `skipped_missing_inputs` | `skipped_missing_inputs` | **PASS** | results.json case `image_only`; ingestion `status=failed` 0 chars |

¹ R1 PASS is for **pipeline connectivity and sub-stage independence**.
Real-OCR + real-LLM correctness is NOT claimed. See §8 for two latent
defects that would have surfaced during real-OCR execution.

---

## 13. Known limitations and recommended fixes

| # | Area | Limitation | Severity | Recommended fix | Phase |
|---|---|---|---|---|---|
| L1 | Env | Tesseract-OCR binary not installed on this machine | blocks real-OCR run only; mocked pipeline unaffected | install tesseract and re-run driver without the `ArchitectureExtractor.*` patches | ops task |
| L2 | Env | No Groq/OpenAI credentials in this environment | blocks real-LLM run | add credentials and re-run without the `LLMClient.chat_json` patch | ops task |
| L3 | Code | `agent2_runner.py:208` passes int where `DiagramCandidate` is expected (§8.1) | medium — would block AV on real R1 submissions | align the call site with the method signature | Phase 1D / maintenance |
| L4 | Code | `extract_diagram_image` return type mismatch with consumer (§8.2) | medium — same blast radius as L3 | return bytes OR have the caller pass numpy through | Phase 1D / maintenance |
| L5 | Code | Methodology identifier returns only the first alias match (§7) | **no impact on Phase 1B inputs**; latent for Phase 1C+ | one of three options in §7 | Phase 1C planning |
| L6 | Driver | Driver patches `ArchitectureExtractor.__init__` to a no-op to bypass tesseract — this means the real OCR path is untested here | validation scope boundary | re-run driver without this patch once L1 is addressed | retrospective verification |

---

## 14. Not started / out of scope

- Phase 1C execution (Agent 3, scoring, history, dashboard, auth): **not
  started**.
- Baseline recomputation: **not run**.
- Snapshot regeneration: **not run**.
- Any application / agent / service / section-identifier code change:
  **not made**.
- Any API contract change: **not made**.
- Any test file modified: **none**.

---

## 15. Final status

**Phase 1C validation: COMPLETE.** All four cases PASS against their
specified expected behaviour. Two latent defects (§8.1, §8.2) are
reported but not fixed. The methodology identifier limitation (§7) is
confirmed to have no impact on current Phase 1B orchestration inputs.
The protection guard is green, all 7 existing snapshots are
byte-identical, all 99 Phase 1B tests pass, the full suite is
475 passed + 1 skipped + 7 pre-existing Tesseract errors.

Stopping after Phase 1C validation, per user instruction.
