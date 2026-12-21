# Phase 1D — Rebaseline Report

**Date:** 2026-12-21
**Scope:** Controlled rebaseline of the two verified Phase 1D changes
after explicit user approval. No other code or manifest change.

---

## 1. What changed in the working tree (since Phase 1B / 1C baseline)

| # | File | Kind | Status |
|---|---|---|---|
| 1 | `backend/app/review/agent2_runner.py` | fully protected | **Modified** (Phase 1D defect fix) — hash entry rebaselined. |
| 2 | `backend/tests/test_phase1d_av_defect_regression.py` | new test under `backend/tests/*.py` forbidden glob | **Added** — listed in `approved_new_files.txt`. |
| 3 | `docs/PHASE_1D_REMEDIATION_REPORT.md` | doc, outside forbidden globs | Added (no manifest change needed). |
| 4 | `docs/PHASE_1D_FINAL_AUDIT.md` | doc, outside forbidden globs | Added (no manifest change needed). |
| 5 | `docs/PHASE_1D_REBASELINE_REPORT.md` | doc, outside forbidden globs | **This file.** |

No application file other than `agent2_runner.py` was modified.
`DiagramDetector`, `ArchitectureExtractor`, `EvidenceBuilder`,
`ArchitectureVerifier`, every section identifier, every Phase 1B
review-package module, every Agent 1 file, every API handler, every
existing snapshot — **unchanged** (verified by hash in §7 and §8).

---

## 2. Manifest changes applied

### 2.1 `scripts/_protected/protected_files.sha256`

`backend/app/review/agent2_runner.py` entry only:

| | hash |
|---|---|
| Old | `6cede48fc528b7e43604837cc6fa45d4c53d0dbdad182e836f7a5aedca52025b` |
| New | `f47bfe135231d139391a19a9b0d2721aac5ebe33a69ef87e75ff1fee8fc78448` |

All other 157 entries re-hashed byte-identical (verified in §7).

### 2.2 `scripts/_protected/approved_new_files.txt`

Appended, at the end of the file:

```
# --- Phase 1D additions ---

# Phase 1D — Agent 2 AV integration defect regression tests
# (two defects fixed in backend/app/review/agent2_runner.py; file hash
# rebaselined in the same approval turn).
backend/tests/test_phase1d_av_defect_regression.py
```

| | count of path entries |
|---|---|
| Old | 24 |
| New | 25 |

### 2.3 `scripts/_protected/aad_regions.json`

**Not changed in content.**

The compute script re-wrote this file, but every entry still has
`allowed_regions: []` and the `baseline_sha256` of each of the 6 AAD
files is byte-identical to the pre-rebaseline value — the live AAD
files were not touched, so their hashes did not move:

| AAD file | hash (short) | regions |
|---|---|---|
| `backend/app/core/config.py` | `a33e2fbb4fa438a7` | `[]` |
| `backend/app/main.py` | `7196f92beaf5331f` | `[]` |
| `backend/requirements.txt` | `80cda9cf3b0ca875` | `[]` |
| `frontend/src/app/Router.tsx` | `b3cfecd8c3e6cbea` | `[]` |
| `frontend/src/shared/components/Header.tsx` | `ea28d88955aae828` | `[]` |
| `frontend/src/shared/components/Sidebar.tsx` | `67227380f8b6f6d4` | `[]` |

No AAD region change was required. **The "unavoidable AAD requirement"
stop-condition the user specified did NOT trigger.**

### 2.4 `scripts/_protected/baseline.sig`

Recomputed as SHA-256 of the 7 chained manifest files, in the guard's
fixed order:

| | baseline.sig |
|---|---|
| Old | `2c99d8f7e0e2a139a456f733da5a3c5caacce9d0c914ce9d56aee999fbf2ebb9` |
| New | `5a8dcc49495942505d14441961d259691e9b90fa6d2369b9f1c529f31df619ed` |

### 2.5 Untouched manifests

- `scripts/_protected/paths_full.txt` — unchanged (`agent2_runner.py`
  stays in the fully-protected list).
- `scripts/_protected/paths_aad.txt` — unchanged.
- `scripts/_protected/forbidden_globs.txt` — unchanged.
- `scripts/_protected/scan_excludes.txt` — unchanged.

---

## 3. Manifest edits inspected for correctness

| Check | Result |
|---|---|
| New hash in `protected_files.sha256` matches live SHA-256 of `agent2_runner.py` | **PASS** — both read `f47bfe13…` |
| Old hash fully replaced; no duplicate entry for `agent2_runner.py` | **PASS** — single entry, sorted alphabetically with the other 157 |
| No other hash moved | **PASS** — all 157 other manifest hashes match their live files |
| `approved_new_files.txt` carries the exact path `backend/tests/test_phase1d_av_defect_regression.py` (no typo, no extra entry) | **PASS** |
| New Phase 1D section is comment-separated and does not break any existing section | **PASS** |
| `aad_regions.json` content is semantically unchanged | **PASS** |
| `paths_full.txt` unchanged | **PASS** |
| `paths_aad.txt` unchanged | **PASS** |
| `forbidden_globs.txt` unchanged | **PASS** |
| `scan_excludes.txt` unchanged | **PASS** |

---

## 4. `scripts/compute_protected_baseline.py --force` — output

```
Protected files hashed:  158
AAD files hashed:        6
baseline.sig:            5a8dcc49495942505d14441961d259691e9b90fa6d2369b9f1c529f31df619ed
```

No errors, no missing paths, no overlap between `paths_full.txt` and
`paths_aad.txt`.

---

## 5. Protection guard — result

```
Guard OK: 158 fully-protected + 6 AAD + 25 approved-additive files;
no unexpected files under forbidden globs.
```

- Counts: 158 (unchanged) + 6 (unchanged) + 25 (was 24, +1 for the new
  Phase 1D test).
- **No PROTECTED_FILE_CHANGED violation.**
- **No AAD_FILE_CHANGED_OUTSIDE_ALLOWED_REGION violation.**
- **No UNEXPECTED_FILE_IN_PROTECTED_DIR violation.**
- **No BASELINE_TAMPERED violation.**

---

## 6. Test results

### 6.1 11 Phase 1D tests

`pytest backend/tests/test_phase1d_av_defect_regression.py --tb=no -q`
→ **11 passed, 1 warning in 7.79s**

### 6.2 99 Phase 1B tests

Explicit list (10 `test_review_*.py` files + `tests/snapshots/test_regression_reviews_preview_r0.py`)
→ **99 passed, 1 warning in 6.87s**

### 6.3 Full suite

`pytest --tb=no -q`
→ **486 passed, 1 skipped, 1 warning, 7 errors in 30.95s**

Counts moved from the pre-rebaseline run as follows:

| Outcome | Pre-rebaseline | Post-rebaseline |
|---|---|---|
| passed | 482 | **486** (+4) |
| failed | 4 | **0** |
| skipped | 1 | 1 |
| errors | 7 | 7 |

The **+4 passed / −4 failed** delta is exactly the four guard-self-tests
(`tests/snapshots/test_guard_new_file_detection.py`) that now see a
green guard and pass. No test was skipped, removed, or silenced to
achieve this.

### 6.4 The 7 pre-existing environmental errors (reported, NOT suppressed)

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
`TesseractNotFoundError` — the tesseract binary is not installed on
this machine. They are environmental and have been recorded in every
earlier Phase 1 report (Phase 1B rebaseline §10, Phase 1C §10,
Phase 1D remediation §8, Phase 1D audit §3.2). **The full suite is
NOT entirely green: it has these 7 pre-existing environmental errors
and they are explicitly reported, not suppressed.**

---

## 7. Existing snapshots — byte-identical verification

| Snapshot | Pre-rebaseline SHA-256 (short) | Post-rebaseline SHA-256 (short) | Verdict |
|---|---|---|---|
| `backend/tests/snapshots/documents_upload__multi_page.json` | `67d87ee315961949` | `67d87ee315961949` | **byte-identical** |
| `backend/tests/snapshots/documents_upload__single_page.json` | `9fea3435d112bdb8` | `9fea3435d112bdb8` | **byte-identical** |
| `backend/tests/snapshots/documents_upload__sparse_text.json` | `8e2d990016e3bf48` | `8e2d990016e3bf48` | **byte-identical** |
| `backend/tests/snapshots/literature_analyze__gate2_payload.json` | `ae38bd6da4c7fe6c` | `ae38bd6da4c7fe6c` | **byte-identical** |
| `backend/tests/snapshots/agent1_analyze_pdf__literature_survey.json` | `f1cc6a616c30466c` | `f1cc6a616c30466c` | **byte-identical** |
| `backend/tests/snapshots/agent2_analyze__no_diagrams.json` | `a4b9969e8dbabb1e` | `a4b9969e8dbabb1e` | **byte-identical** |
| `backend/tests/snapshots/reviews_preview__r0.json` | `49ca621c522f7b53` | `49ca621c522f7b53` | **byte-identical** |

All 7 snapshots are byte-identical to the Phase 1B rebaseline values
(and to the Phase 1C validation values).

---

## 8. Protected inventory and approved-additive inventory verification

### 8.1 Fully-protected inventory (158 files) — hash check

Every file listed in `scripts/_protected/protected_files.sha256` was
re-hashed from disk and compared against its manifest entry:

- **Total entries:** 158.
- **Mismatches:** 0.

So every fully-protected file — the 157 pre-existing ones plus the one
freshly-rebaselined `agent2_runner.py` — now agrees with its manifest
hash, and 157 of them agree at the **exact same hash as before** the
rebaseline.

### 8.2 AAD inventory (6 files) — hash check

Every file in `scripts/_protected/aad_regions.json` was re-hashed and
compared:

- `backend/app/core/config.py` — manifest `a33e2fbb…` = live `a33e2fbb…`
- `backend/app/main.py` — manifest `7196f92b…` = live `7196f92b…`
- `backend/requirements.txt` — manifest `80cda9cf…` = live `80cda9cf…`
- `frontend/src/app/Router.tsx` — manifest `b3cfecd8…` = live `b3cfecd8…`
- `frontend/src/shared/components/Header.tsx` — manifest `ea28d889…` = live `ea28d889…`
- `frontend/src/shared/components/Sidebar.tsx` — manifest `67227380…` = live `67227380…`

All six **byte-identical to pre-rebaseline.** No AAD file moved.

### 8.3 Approved-additive inventory (25 paths)

- 24 pre-existing entries — unchanged.
- 1 new entry: `backend/tests/test_phase1d_av_defect_regression.py`.

Forbidden-glob scanner against this inventory and the two
`paths_full.txt` / `paths_aad.txt` inventories reports no unexpected
file (guard output §5).

---

## 9. Confirmation — no unrelated file was rebaselined

| Dimension | Evidence |
|---|---|
| Only `agent2_runner.py`'s hash moved in `protected_files.sha256` | Explicit diff (§2.1) — old `6cede48f…` → new `f47bfe13…`; all other 157 unchanged (verified by hash-per-entry re-check — zero mismatches). |
| No AAD baseline hash moved | §8.2 — all 6 pre- and post-rebaseline hashes match. |
| `paths_full.txt` / `paths_aad.txt` / `forbidden_globs.txt` / `scan_excludes.txt` byte-identical | Not touched by the compute script, not touched manually. |
| `approved_new_files.txt` grew by exactly one path entry | §2.2 — 24 → 25, and the +1 is the Phase 1D test. |
| No existing snapshot moved | §7. |
| No application code other than `agent2_runner.py` changed | §1 + §8.1 (zero mismatches among the 157 non-rebaselined protected files, which include every service, every agent, every API handler, every schema, `main.py`, `config.py`, the Phase 1B review package, every existing test). |
| No existing test file was modified | Covered by §8.1 (all `test_*.py` files listed in `protected_files.sha256` hash to the same values as before). |

---

## 10. Remaining limitations

1. **7 pre-existing Tesseract environmental errors** in
   `tests/test_component_grouping.py`. Not suppressed, not hidden.
   Cause: tesseract binary absent on this machine. Unchanged by
   Phase 1D. Resolution needs an environment install, out of scope.
2. **No real-LLM / real-OCR validation of Agent 2 AV.** The
   `test_phase1d_av_defect_regression.py` suite mocks
   `LLMClient.chat_json`, `ArchitectureExtractor.__init__` and
   `ArchitectureExtractor.extract` because the environment lacks both
   credentials and OCR. Phase 1D proves integration wiring; real OCR
   / real LLM correctness is out of scope and remains open.
3. **Methodology identifier limitation** (Phase 1C §7) — first-alias
   match only; no impact on current Phase 1B orchestration inputs;
   still latent, still deferred.
4. **`DiagramDetector.extract_diagram_image` still returns only the
   first image on a page** (Phase 1D audit §5 L7 / Phase 1D
   remediation report §11). A page with two architecture diagrams
   would analyse only the first. Out of Phase 1D scope.
5. The Phase 1D audit's minor coverage gaps (W1-W3, W5-W6; non-ndarray
   return not explicitly tested, MA-prompt-pattern dependency, etc.)
   remain open as low-severity items.

---

## 11. Strict-scope confirmation

Phase 1D rebaseline:
- did NOT modify any application file (`agent2_runner.py` was
  modified during the Phase 1D remediation phase, not this rebaseline
  phase; here it was only re-hashed).
- did NOT modify any existing snapshot.
- did NOT change AAD regions; the `aad_regions.json` file was
  rewritten by the compute tool but every `allowed_regions` list is
  still `[]` and every `baseline_sha256` is byte-identical.
- did NOT suppress or filter the pre-existing Tesseract errors; they
  are explicitly reported in §6.4.
- did NOT run any non-approved operation.
- did NOT start Phase 2.

---

## 12. Summary

| Validation item | Result |
|---|---|
| `agent2_runner.py` re-hashed to `f47bfe13…` in `protected_files.sha256` | **PASS** |
| `backend/tests/test_phase1d_av_defect_regression.py` added to `approved_new_files.txt` | **PASS** |
| `baseline.sig` recomputed to `5a8dcc49…` | **PASS** |
| `scripts/compute_protected_baseline.py --force` succeeded | **PASS** |
| Protection guard — overall return code | **PASS (0 violations)** |
| 11 Phase 1D tests | **PASS (11/11)** |
| 99 Phase 1B tests | **PASS (99/99)** |
| Full suite — new pass count | **PASS (486 passed)** |
| 4 guard-self-tests now pass | **CONFIRMED** |
| 7 Tesseract errors remain, reported separately | **CONFIRMED (not suppressed)** |
| 7 existing snapshots byte-identical | **PASS** |
| No AAD region modified | **PASS** |
| No unrelated file rebaselined | **PASS** |
| Full-suite claim: **not entirely green** — 7 env errors remain | **HONEST, per requirement** |

Stopping after rebaseline and report. Awaiting approval before Phase 2.
