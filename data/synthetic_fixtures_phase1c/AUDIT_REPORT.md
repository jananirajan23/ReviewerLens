# Synthetic Fixture Dataset — Pre-Phase-1C Audit (read-only)

Audit of the four PDFs under `data/synthetic_fixtures_phase1c/`. No file
outside this directory was modified. The fixtures themselves were NOT
regenerated for this audit — every observation below is on the committed
copies produced in the previous turn.

## 1. Why only 7 of 8 references are detected — ROOT CAUSE FOUND

### Observation

`parse_reference_entries` returns 7 entries from both the R0 and R1
References section.

### Trace (R0 — identical cause in R1)

Section identifier `identify_references_section` correctly locates the
"References" heading and returns the full section body. A line-by-line
regex trace of that body shows:

| PDF line | `_REFERENCE_HEAD_RE` match | Head prefix |
|---:|:---:|---|
| 4  | HEAD | `[1]` |
| 6  | HEAD | `[3]` |
| 8  | HEAD | `[4]` |
| 10 | HEAD | `[5]` |
| 12 | HEAD | `[6]` |
| 14 | HEAD | `[7]` |
| 16 | HEAD | `[8]` |

**Reference `[2]` is simply absent from the rendered page.** The parser
finds every entry that is in the PDF.

### Root cause

In `data/synthetic_fixtures_phase1c/generate_fixtures.py`, the
`write_references` function places each entry in a fixed 36-point-tall
rectangle via PyMuPDF's `insert_textbox`, then advances the cursor by 30
points. Entry `[2]` — "L. Chen, M. Suzuki, and T. Okafor, 'Edge
convolutional networks for arrhythmia detection,' …" — is the single
longest citation in the list. At the chosen font size (10 pt body) it
wraps to three visible lines, which cannot fit in 36 pt. `insert_textbox`
returns a negative "did-not-fit" code, which the generator does NOT check,
so the entry is silently dropped while the cursor still advances.

### What this means for the pipeline

- **The reference extractor (`parse_reference_entries`) is not at fault.**
  All 7 head lines in the rendered text are detected; all 7 multi-line
  bodies are reassembled correctly.
- **The fixture mis-represents what it claims.** The MANIFEST says 8
  references; the PDF renders 7. Downstream components see 7.

### Resolution status

**Unresolved by design — I was instructed not to modify the extractor,
and I am not modifying the fixture mid-audit.** A future fixture
regeneration would need to (a) render references with a growable
rectangle (e.g. compute wrapped height before insertion, or use
`insert_text` line-by-line), and (b) check the `insert_textbox` return
value and fail loudly on overflow. The fix lives entirely in
`generate_fixtures.py` and does not touch any protected file. For
Phase 1C validation purposes, treat the fixtures as having 7 references.

## 2. R0 "Proposed Approach" detected as Methodology — overlap is intentional

### Observation

`identify_methodology` on R0 returns `status=found`, `heading_found="5. Proposed Approach"`, `start_page=3`, `method_used=deterministic`.

### Trace — the alias list

`backend/app/review/section_identifiers/methodology.py` declares:

```python
METHODOLOGY_ALIASES: list[str] = [
    "methodology",
    "methods",
    "method",
    "research methodology",
    "proposed methodology",
    "approach",
    "proposed approach",
    "implementation methodology",
]
```

### Explanation

The alias `"proposed approach"` matches R0's heading `"5. Proposed
Approach"` exactly. The methodology identifier is INTENDED to collapse
"Proposed Approach" and "Methodology" into one concept because capstone
reports in this domain frequently use the two headings interchangeably,
and the deterministic heading matcher cannot distinguish semantic intent
from heading text alone.

The **R1** fixture contains both `"5. Proposed Approach"` and
`"10. Implementation Methodology"`. The identifier's first match wins
(it walks headings in document order), so `heading_found` on R1 is
`"5. Proposed Approach"` as well; the `"10. Implementation Methodology"`
heading is covered by the same section but not reported as the primary
match.

### What this means for Phase 1C

- The methodology status in R0 is a **predictable alias overlap**, not a
  bug. It will reliably surface in any R0 that uses the word "approach".
- If Phase 1C needs to distinguish "proposed approach" (an R0 concept)
  from "implementation methodology" (an R1 concept), it must change the
  alias list OR introduce a stage-aware identifier. That decision is
  **out of scope for fixture preparation** and belongs in the Phase 1C
  plan.

### Resolution status

Not a defect. Documented.

## 3. Explicit stage mapping for each fixture

The stage used when the fixture is fed to `POST /api/reviews/preview` is
NOT a property of the PDF; it is a Form field on the HTTP request. The
mapping chosen for Phase 1C validation:

| Fixture | Stage to use | Rationale |
|---|---|---|
| `synthetic_r0_complete.pdf` | **R0** | Happy-path R0. Exercises Agent 1 end-to-end; Agent 2 (AV + MA) returns `NOT_APPLICABLE` by the stage matrix at [stages.py:is_agent2_applicable](backend/app/review/stages.py). |
| `synthetic_r1_complete.pdf` | **R1** | Happy-path R1. Exercises Agent 1 AND Agent 2 AV AND Agent 2 MA. See §4 below for a caveat about AV. |
| `synthetic_incomplete.pdf` | **R1** | Deliberately missing Research Gap and References, and missing Architecture/Modules. Expected shape: Agent 1 → `SKIPPED_MISSING_INPUTS` (REFERENCES not present); Agent 2 AV → `SKIPPED_MISSING_INPUTS`; Agent 2 MA → `SKIPPED_MISSING_INPUTS`. At R0 the Agent 2 half would be `NOT_APPLICABLE` and not meaningfully exercise the missing-input gating, so R1 is used to test it. |
| `synthetic_image_only.pdf` | **R1** | Degenerate text-free input. At R0 the Agent 2 half is `NOT_APPLICABLE` and would not test anything new; at R1 every input check must handle a zero-text document. |

## 4. Image-only PDF handling — distinguishing the four cases

### A. Absent embedded text

Confirmed. `extract_document(bytes, "synthetic_image_only.pdf")` returns
an `ExtractedDocument` with:

- `page_count = 2`
- `sum(len(pg.text) for pg in pages) = 0`
- `extraction_metadata.extraction_status = failed`
- `extraction_metadata.pages_without_text = 2`
- **No exception raised.** The existing `pdf_ingestion.py` deliberately
  returns a document with `status=failed` instead of raising, so the
  caller can decide how to respond
  ([pdf_ingestion.py:92](backend/app/services/pdf_ingestion.py#L92)).

### B. OCR availability

`backend/app/services/pdf_ingestion.py` has an explicit comment at
[line 12](backend/app/services/pdf_ingestion.py#L12):

> "OCR is NOT included; if scanned PDFs need to be supported later, an
> OCR layer can be introduced that pre-processes the bytes before they
> reach `extract_document`."

An OCR module `services/architecture_ocr.py` exists, but it is scoped to
**architecture diagrams specifically**, not to body text. There is no
text-OCR path for scanned reports.

**Therefore: OCR of body text is not supported by the current
application. The image-only fixture exercises the "no text available"
branch, not the "OCR" branch.**

### C. OCR execution failure

Not applicable: there is no body-text OCR layer to fail. The seven
`TesseractNotFoundError` errors in `tests/test_component_grouping.py`
are from the **architecture-OCR** path used by the diagram verifier,
not by document ingestion. They are environmental and unrelated to this
fixture.

### D. Graceful application behaviour — trace

For `synthetic_image_only.pdf` at stage R1, the expected pipeline
behaviour is:

1. **API layer (`api/reviews.py`)**: file passes extension and size
   checks; `run_review` is called.
2. **Orchestrator**: slot acquired, three LLM clients built,
   `SharedDocument.build` runs on the worker thread.
3. **`SharedDocument.build`** calls `extract_document(...)` → returns
   doc with `status=failed`, `pages=[empty, empty]`. The call does NOT
   raise. The orchestrator continues.
4. **Section identifiers** walk `document.pages[i].text` which is empty;
   each returns `status=not_found`. The claim "every section is
   NOT_FOUND" is therefore accurate for this specific fixture, but it
   is NOT a universal rule — it holds because text extraction yielded
   zero characters.
5. **Agent 1**: `agent1_inputs(registry)` reports LITERATURE and
   REFERENCES missing. Status: `SKIPPED_MISSING_INPUTS`.
6. **Agent 2 AV**: `shared.diagram_candidates()` → `DiagramDetector`
   returns `[]` (verified by probe below). The AV runner will return
   `SKIPPED_MISSING_INPUTS` with reason "No architecture diagrams were
   confidently identified".
7. **Agent 2 MA**: `agent2_ma_inputs(registry)` reports MODULES and
   OBJECTIVES missing. Status: `SKIPPED_MISSING_INPUTS`.
8. **Combined result**: `aggregate_statuses([SKIPPED_MISSING_INPUTS,
   SKIPPED_MISSING_INPUTS])` → `SKIPPED_MISSING_INPUTS`. `processing_warnings`
   name both agents.
9. **HTTP**: 200 OK with the above body. **The service does NOT crash.**

### Direct probe

```
synthetic_image_only.pdf:  diagram_candidates = 0
synthetic_r1_complete.pdf: diagram_candidates = 0     ← see §5
```

The image-only fixture returns 0 diagram candidates because
`DiagramDetector._detect_page_diagrams` filters out full-page images at
[diagram_detection.py:188](backend/app/services/diagram_detection.py#L188):

```python
if coverage_ratio > self.max_diagram_ratio:
    continue
```

Each page of `synthetic_image_only.pdf` is one full-page image whose
coverage ratio exceeds the threshold, so no false-positive "diagram" is
raised. Good.

## 5. UNRESOLVED ISSUE — R1 architecture diagram is invisible to the detector

This was NOT in the original audit question but surfaced during the
probe and must be reported.

### Observation

```
synthetic_r1_complete.pdf: diagram_candidates = 0
```

### Root cause

`DiagramDetector._detect_page_diagrams` extracts candidates via
`page.get_images(full=True)` at
[diagram_detection.py:157](backend/app/services/diagram_detection.py#L157).
That call returns **only embedded raster image objects** (PDF XObject
images). Our R1 generator renders the architecture diagram using
PyMuPDF's vector drawing primitives — `page.draw_rect` and
`page.draw_line` — which are stored as content-stream path operators,
not as image objects. The detector therefore sees nothing on the
architecture page.

### Pipeline consequence at Phase 1C

For `synthetic_r1_complete.pdf` at stage R1:

- Agent 1 should run normally (literature + references present).
- Agent 2 **AV** will NOT exercise `ArchitectureExtractor`,
  `EvidenceBuilder`, or `ArchitectureVerifier` — it will return
  `SKIPPED_MISSING_INPUTS` with the "No architecture diagrams were
  confidently identified" reason, exactly as for the image-only fixture.
- Agent 2 **MA** should run normally against the Modules section.

So the R1 fixture as it stands **exercises Agent 2 MA but not Agent 2
AV's verification phase**. Phase 1C AV validation needs either:
1. A fixture whose architecture page contains an embedded raster
   image of the diagram (change the generator to render the diagram
   to PNG with Pillow, then `page.insert_image(...)` it), or
2. A real report with an embedded diagram image.

### Resolution status

**Unresolved by design.** Per the audit's "do not modify any files"
restriction, no change was made. Flagging it here so Phase 1C planning
can decide on option 1 or option 2 before AV validation begins.

## 6. Summary table

| Finding | Status | Where to fix |
|---|---|---|
| Ref `[2]` dropped by `insert_textbox` overflow | **Unresolved (fixture-side)** | `generate_fixtures.py::write_references` — grow row height, or check return code |
| Methodology alias overlaps "Proposed Approach" | **Working as designed** | N/A unless Phase 1C changes requirements |
| Stage mapping defined | **Done (this report, §3)** | Phase 1C test harness consumes this table |
| Image-only pipeline behaviour | **Working as designed** | OCR body-text support is out of Phase 1B scope |
| R1 vector diagram invisible to detector | **Unresolved (fixture-side)** | `generate_fixtures.py::draw_architecture_diagram` — render to raster + `insert_image` |

## 7. What was NOT done during this audit

- Application code not modified.
- Existing tests, snapshots, configuration, manifests, protection baselines not modified.
- Protection baseline not regenerated (`baseline.sig` still
  `2c99d8f7e0e2a139a456f733da5a3c5caacce9d0c914ce9d56aee999fbf2ebb9`).
- No features added.
- Phase 1C execution not started.
- All four PDFs preserved; the fixture directory was not touched beyond
  writing this audit report.

Stopping after audit.
