# Synthetic Fixture Dataset — v2 Correction Report

Addresses the three issues raised in the post-audit review. All corrections
land in new files with `_v2` suffixes; the four original PDFs remain
byte-identical on disk.

---

## 1. Reference rendering — FIXED

### What changed

A new rendering path in `generate_fixtures_v2.py::write_references_v2`:

1. Every reference is wrapped line-by-line with Python's `textwrap`
   (body font 10 pt, 100-char budget).
2. The required vertical space is computed BEFORE the first
   `page.insert_text` call for an entry: `needed = len(lines) *
   line_height + 4`. `ensure_space` moves to a fresh page if the entry
   would not fit, so no entry is split and no entry is dropped.
3. Each physical line is placed with `page.insert_text` — not
   `page.insert_textbox`. `insert_text` has no "did not fit" return
   path; the write either succeeds or the entry is moved to the next
   page in step 2.
4. The wrap output is post-processed to protect against a known
   false-positive in the existing `parse_reference_entries` parser —
   see **1b** below.

### 1b. False positive discovered during correction

An intermediate v2 run showed 9 "entries" parsed instead of 8. The extra
entry had index `2023`. Root cause: `parse_reference_entries` matches
`^\s*(?:\[\s*\d+\s*\]|\d+[\.\)])\s+\S` — a line like
`"2023. [SYNTHETIC FIXTURE]"` (which `textwrap` produces when it
wraps "arXiv:2309.00000 (synthetic), 2023. [SYNTHETIC FIXTURE]") is a
valid parser head.

Per the audit's restriction **not to modify the extractor**, the fix
lives in the fixture generator. `_wrap_reference` now applies the exact
same `_PARSER_HEAD_RE` to every non-first wrapped line; any line that
would be a false head is "pulled back" one word at a time onto the
previous line using a non-breaking space (`\u00a0`), until no
continuation line matches the head pattern.

The non-breaking space means `textwrap` cannot re-split there on a later
pass; the extracted text preserves the glyph (fitz extracts `\u00a0` as
`\xa0`) and the parser's `\s*` prefix consumes it, so matching of the
legitimate `[N]` heads is unaffected.

### Verification

```
synthetic_r0_complete_v2.pdf: 8 entries, indices=[1, 2, 3, 4, 5, 6, 7, 8]
synthetic_r1_complete_v2.pdf: 8 entries, indices=[1, 2, 3, 4, 5, 6, 7, 8]
```

Every citation is visible in the extracted text; ordering is correct; no
false-positive heads.

---

## 2. Architecture diagram — FIXED

### What changed

`generate_fixtures_v2.py::_render_architecture_png` builds the diagram as
an in-memory PNG using Pillow:

- 1600 × 1000 raster.
- Seven labelled component boxes (same labels as the Architecture
  Component Descriptions in section 7 — one-for-one).
- Six directed arrows with explicit triangular arrowheads — the same
  edges as v1.
- Figure caption written into the image.

`draw_architecture_diagram_v2` then calls `page.insert_image(rect,
stream=png_bytes)` to embed the raster as a PDF image XObject. The
rectangle height is deliberately less than the page content area so
`DiagramDetector`'s `coverage_ratio > max_diagram_ratio` guard at
[diagram_detection.py:188](../../backend/app/services/diagram_detection.py#L188)
does not drop it as a full-page image.

### Verification (direct probe, NOT a claim of verifier correctness)

```
synthetic_r1_complete_v2.pdf:
  embedded_images = 1
  diagram_candidates = 1
    id=page4_img1  page=4  status=architecture  conf=0.85
    caption='Figure 1. SmartHealth architecture. Component labels here match section 7 one-fo...'
```

### What this probe does and does NOT prove

- **Proves**: the R1 v2 fixture is now visible to
  `DiagramDetector.detect_diagrams`. AV's "no architecture diagram
  confidently identified" short-circuit will not fire for this fixture.
- **Does NOT prove**: that `ArchitectureExtractor`, `EvidenceBuilder` or
  `ArchitectureVerifier` produce correct output against the drawn
  diagram. Those components call a vision-capable LLM and the verifier
  has its own OCR path. Their behaviour against this fixture cannot be
  verified without running the actual Phase 1C validation — which is
  out of scope for this correction turn. The audit result is limited
  to: the detection gate opens.

---

## 3. Methodology identification — documented limitation

### What the identifier does

`identify_methodology` calls
[identify_by_aliases(document, METHODOLOGY_ALIASES, …)](../../backend/app/review/section_identifiers/methodology.py).
`identify_by_aliases` in turn calls `find_heading_match`
([_base.py:49-63](../../backend/app/review/section_identifiers/_base.py#L49))
which walks pages in order and returns the FIRST page whose first lines
match any alias:

```python
for idx, page in enumerate(document.pages):
    for raw_line in _first_lines_of_page(page):
        norm = normalise_heading_line(raw_line)
        if norm in alias_set:
            return idx, raw_line.strip()
return None
```

The `METHODOLOGY_ALIASES` list contains **both** "proposed approach" and
"implementation methodology" — so in a document that has both headings,
the identifier picks whichever appears first in the PDF. The body
returned (`section_text`) is bounded by the next heading-looking page,
not by the next alias match.

### Verified behaviour on R1 (both headings present)

```
R1: status=found  heading_found="5. Proposed Approach"
    start_page=3  end_page=3
    section_text length = 927 chars   (page-3 content only)
```

The "10. Implementation Methodology" heading on page 7 is **NOT**
reported. Its body text is not in `section_text`.

### Independent identification — NOT POSSIBLE with the current identifier

A single call to `identify_methodology(document)` can return at most one
match. There is no `find_all=True`, no second-match API, and no
disambiguation parameter on the public surface. If Phase 1C needs the
two sections independently, options (all outside this correction's
scope) are:

| Option | Scope of change |
|---|---|
| Add a second identifier with a disjoint alias set (e.g. a `proposed_approach.py` using only `{"proposed approach", "approach"}`) | New file under `backend/app/review/section_identifiers/` — application code change. |
| Change `METHODOLOGY_ALIASES` to exclude "proposed approach"/"approach" | Modifies the existing identifier — explicitly forbidden by the audit instruction. |
| Extend `find_heading_match` to return every match | Modifies `_base.py` — identifier change. |

Since all three options modify application code, they are deferred to
Phase 1C planning. **Current limitation for the fixtures: at R1 the
methodology identifier reports "5. Proposed Approach" even though
"10. Implementation Methodology" is present with full body text.**

### What the fixture guarantees regardless

Both PDFs still contain both headings and the full body text under each.
Any Phase 1C logic that chooses to re-scan `document.pages` for a
specific heading can find "10. Implementation Methodology" in R1 v2 at
page 7 — the content is simply not surfaced by the current identifier.

---

## 4. Preservation of originals

### Original v1 PDFs — byte-identical SHA-256 digests

| File | Before correction | After correction |
|---|---|---|
| synthetic_r0_complete.pdf   | `ec4408392420ed04…` | `ec4408392420ed04…` ✓ |
| synthetic_r1_complete.pdf   | `859a3a74e9d50f08…` | `859a3a74e9d50f08…` ✓ |
| synthetic_incomplete.pdf    | `6423403336cce795…` | `6423403336cce795…` ✓ |
| synthetic_image_only.pdf    | `c733a94194b2fb74…` | `c733a94194b2fb74…` ✓ |

### Directory inventory after correction

| File | Role |
|---|---|
| `generate_fixtures.py`         | v1 generator (unchanged) |
| `generate_fixtures_v2.py`      | v2 generator (new; imports constants from v1 so content cannot drift) |
| `synthetic_r0_complete.pdf`    | v1 original (preserved) |
| `synthetic_r0_complete_v2.pdf` | **v2 corrected** |
| `synthetic_r1_complete.pdf`    | v1 original (preserved) |
| `synthetic_r1_complete_v2.pdf` | **v2 corrected** |
| `synthetic_incomplete.pdf`     | v1 (no correction needed) |
| `synthetic_image_only.pdf`     | v1 (no correction needed) |
| `MANIFEST.md`                  | now includes v2 entries |
| `AUDIT_REPORT.md`              | previous audit (unchanged) |
| `CORRECTION_REPORT.md`         | this file |

---

## 5. Protection verification — all green, nothing regenerated

| Check | Result |
|---|---|
| `scripts/_protected/baseline.sig` | Unchanged: `2c99d8f7e0e2a139a456f733da5a3c5caacce9d0c914ce9d56aee999fbf2ebb9` |
| `scripts/guard_no_existing_service_edits.py` | Guard OK: 158 fully-protected + 6 AAD + 24 approved-additive files; no unexpected files under forbidden globs. |
| All 7 existing test snapshots (6 pre-Phase-1B + 1 Phase-1B R0) | Byte-identical digests vs. post-rebaseline state. |
| Application code, agent code, service code | Not modified. |
| Existing tests, snapshots, configuration | Not modified. |
| Protection manifests (`paths_full.txt`, `paths_aad.txt`, `approved_new_files.txt`, `forbidden_globs.txt`, `aad_regions.json`, `baseline.sig`, `protected_files.sha256`) | Not modified. |
| Reference extractor, diagram detector, methodology identifier | **Not modified** (per audit restriction). |
| Baseline recomputation | **Not run.** |
| Phase 1C validation | **Not started.** |

---

## 6. Section-presence matrix — v2 corrected fixtures

| Fixture | Lit. | Arch. heading | Arch. diagram detected | Modules | Methodology (reported) | References | Refs parsed |
|---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| synthetic_r0_complete_v2.pdf | ✓ | — | — | — | ✓ ("5. Proposed Approach") | ✓ | **8 of 8** |
| synthetic_r1_complete_v2.pdf | ✓ | ✓ ("6. System Architecture") | **✓ (1 candidate, status=architecture, conf=0.85)** | ✓ ("8. Modules") | ✓ ("5. Proposed Approach"; "10. Implementation Methodology" present in doc text but not reported — see §3) | ✓ | **8 of 8** |

## 7. Residual, honestly reported

1. **Methodology identifier's first-match-wins behaviour** stands. The R1 v2 fixture contains both headings; only the first is reported. Fixing this requires an application-code change and is deferred to Phase 1C planning.
2. **AV verification correctness** is NOT claimed. Only diagram detection was probed; the extractor, evidence builder, and verifier LLM paths require actual Phase 1C validation runs.
3. **R1 v2 PDF is ~4.8 MB** (vs. ~30 KB for v1) because the architecture diagram is now a 1600×1000 PNG. File size is inside PyMuPDF's limits and inside the application's `max_upload_size_bytes` default, but worth noting for review.

Stopping after correction.
