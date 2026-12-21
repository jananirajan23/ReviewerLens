# Existing API contracts — Phase 0 snapshot

Observed from the current source (reviewerLens, 2026-12-20). The behaviour
described here is what Phase 1 must preserve. Any Phase 1 change to an
endpoint's URL, method, request shape, response shape, or status codes is a
breaking change and requires an explicit `aad_regions.json` entry plus a
regression-snapshot refresh.

---

## 1. `POST /api/documents/upload`

Implemented in [backend/app/api/documents.py](../backend/app/api/documents.py).

| Field | Value |
|---|---|
| Method | `POST` |
| Path | `/api/documents/upload` |
| Request | `multipart/form-data` with field `file` (PDF bytes) |
| Response (200) | `DocumentUploadResponse` (schemas/document.py) |
| Determinism | Fully deterministic given fixed PyMuPDF; no LLM, no network, no OCR. |

Response shape (observed on the three test fixtures; full byte-exact JSON under
`backend/tests/snapshots/documents_upload__*.json`):

```json
{
  "filename": "single_page.pdf",
  "page_count": 1,
  "pages": [
    { "page_number": 1, "has_text": true, "char_count": 121, "text": "..." }
  ],
  "extracted_text": "...",
  "extraction_metadata": {
    "total_pages": 1,
    "pages_with_text": 1,
    "pages_without_text": 0,
    "total_char_count": 121,
    "extraction_status": "success"
  }
}
```

Status enum observed in `extraction_status`: `success`, `partial` (seen on
`sparse_text.pdf` because the per-page text falls below the meaningful
threshold). A third value (`failed`) is defined in schemas but not reached by
these fixtures.

Error cases (not snapshot-captured; documented from code):

- 400 — `file` missing, empty, or not a PDF (`.pdf` extension required, size > 0).
- 413 — file above `MAX_UPLOAD_MB` (in settings).
- 500 — PyMuPDF raises on a malformed PDF (`DocumentExtractionError`).

Preservation rule for Phase 1: this endpoint is used as a side-effect-free
upload validator by Agents 1 and 2, so its behaviour must not change.

---

## 2. `POST /api/literature/analyze`

Implemented in [backend/app/api/literature.py](../backend/app/api/literature.py).

| Field | Value |
|---|---|
| Method | `POST` |
| Path | `/api/literature/analyze` |
| Request | `application/json`: `LiteratureAnalyzeRequest` (project context + reference list; see schemas/literature.py) |
| Response (200) | `LiteratureAnalyzeResponse` |
| Determinism | LLM-dependent (groq). The code pins model and prompts, but LLM responses themselves are not deterministic across providers/runs. Regression tests use `pytest-mock` (see the existing Gate 2 tests). |

Pipeline (preserved in Phase 1):

1. `citation_extractor` → references array + token stats.
2. `reference_mapper` (deterministic normalisation).
3. `metadata_service` (Semantic Scholar) with graceful fallback.
4. `paper_analysis` → topics, methods, findings (LLM).
5. `topic_analysis` + `objective_alignment` + `research_gap` (LLM).
6. `recommendations` (LLM).
7. `scoring` — deterministic weights summing to 1.0.

Response contains the per-stage results plus `scoring` (0–100 with band) and
`recommendations[]`.

Preservation rule for Phase 1: the request/response schemas are frozen; the
stage boundaries are frozen; the weights and bands are configurable only via
settings (an AAD change to `config.py`), never via a change to this endpoint.

---

## 3. `POST /api/agent1/analyze-pdf`

Implemented in [backend/app/api/agent1.py](../backend/app/api/agent1.py).

| Field | Value |
|---|---|
| Method | `POST` |
| Path | `/api/agent1/analyze-pdf` |
| Request | `multipart/form-data` with field `file` (PDF bytes). |
| Response (200) | `Agent1AnalysisResponse` (schemas/agent1.py) |
| Determinism | Combined: deterministic PDF extraction + deterministic reference parsing + LLM-dependent context/topic analysis. Regression tests need an LLM mock. |

Pipeline (preserved in Phase 1):

1. `pdf_ingestion.extract_document` on the uploaded bytes.
2. `_extract_references` (in `api/agent1.py`) — IEEE-style and plain-line fallback, extracts DOI when present.
3. `section_identifier` — deterministic headings + LLM fallback. Status enum: `FOUND`, `PARTIAL`, `AMBIGUOUS`, `NOT_FOUND`.
4. `project_context_extractor` — title, problem, objectives, approach, research gap. Same status enum.
5. `literature_agent.run_literature_analysis(...)` — the composed pipeline delegating to the services in §2.
6. Evidence packaging via `StructuredEvidence`, honesty rules, verification status (`VerificationStatus` enum).

Response includes `extraction`, `sections`, `references`, `literature_analysis`
(with scoring), `evidence`, and `verification_status`.

Preservation rule for Phase 1: the request shape (`file` multipart field only)
is frozen. Phase 1 adds **new** endpoints under `/api/submissions/*`,
`/api/reviews/*` etc.; it does not change `/api/agent1/analyze-pdf`.

Fixture suitable for regression snapshot (Phase 1): `literature_survey_test_report.pdf`
(verified in Phase 0 to contain Title, Problem Statement, five Objectives,
Proposed Approach, Literature Survey with 12 references, Research Gap, and
References section).

---

## 4. `POST /api/agent2/analyze-architecture`

Implemented in [backend/app/api/agent2.py](../backend/app/api/agent2.py).

| Field | Value |
|---|---|
| Method | `POST` |
| Path | `/api/agent2/analyze-architecture` |
| Request | `multipart/form-data` with field `file` (PDF bytes). |
| Response (200) | `Agent2AnalysisResponse` (schemas/architecture.py) |
| Determinism | Combined: PyMuPDF + OpenCV diagram detection + Tesseract OCR + LLM verification. Not deterministic without mocks on BOTH LLM and OCR. |

Pipeline (preserved in Phase 1):

1. `pdf_ingestion.extract_document`.
2. `diagram_detection` — identifies the architecture diagram page.
3. `architecture_ocr` — Tesseract OCR on the diagram image.
4. `architecture_extraction` — component grouping from OCR text+shape info.
5. `architecture_evidence` — evidence quality metric.
6. `architecture_verification` — LLM-only (text in, verdict out) consistency check.

Response includes `extraction`, `components[]`, `evidence_quality`,
`verification` (with `status` ∈ `CONSISTENT`, `INCONSISTENT`,
`INSUFFICIENT_EVIDENCE`), and a scoring summary.

Preservation rule for Phase 1: the request shape (`file` multipart field only)
is frozen. The response shape is frozen. Module-alignment work added in
Phase 1 lives in a new endpoint, not inside this one.

Note: the Phase 0 environment does not have Tesseract installed, so 7 tests
under `TestComponentGrouping` fail with `TesseractNotFoundError`. This is
recorded as a pre-existing environment issue in
`scripts/_protected/pre_baseline_report.txt`.

---

## 5. Shared contracts

Preserved across all four endpoints:

- **`/health`** returns `{"status":"ok"}` (no auth).
- CORS middleware lets `http://localhost:5173` through (vite dev server
  default). Phase 1 may extend this via an AAD addition in `main.py`.
- Every error response uses FastAPI's default `{"detail": "..."}` body.
- Enumerated statuses are returned as strings matching the Python `Enum.value`
  (e.g. `"FOUND"`, not `0`).

No endpoint currently requires authentication. Phase 1 adds JWT to new
endpoints but leaves these four open so existing clients and tests keep
working during the transition.
