# ReviewerLens

AI-assisted capstone project pre-review system for faculty.

ReviewerLens will eventually help faculty evaluate final-year project reports
by running specialised verification agents over submitted PDFs and producing
evidence-backed findings, scores, and improvement recommendations.

---

## Running the full application

The application runs from `app.server`. A student uploads a report on the
Literature survey or the Architecture diagrams page and gets a score with
feedback; the architecture check also compares the diagram's components with
the report's modules. Faculty see the results and write feedback, which the
student finds under My project. It needs Python 3.12,
Node.js, PostgreSQL 15+ and, for the Agent 2 architecture check, Tesseract OCR.

```bash
pip install -r backend/requirements.txt   # in a virtual environment
python scripts/run_app.py --demo          # then open http://127.0.0.1:8000
```

The script creates a private PostgreSQL cluster in `.local/` on port 5433 the
first time, unless `DATABASE_URL` is already set in `backend/.env`. `--demo`
adds the accounts `admin@`, `faculty@`, `student@` and `teammate@example.com`;
their password is `DEMO_USER_PASSWORD` in `backend/.env`. For a real first
administrator use `python -m app.auth.bootstrap` instead (see `--help`).
Set `LLM_API_KEY` for the agents. A free `SEMANTIC_SCHOLAR_API_KEY` lets them
read the abstracts of cited papers.

`data/demo_reports/` has two sample reports: one with three deliberate mistakes
and one with them corrected (`scripts/make_demo_reports.py` lists them).
`python scripts/dev_db.py backup` saves the data and `restore` brings it back,
for example to repeat a demonstration.
Diagrams must be embedded as images; ones drawn as PDF vectors are not detected.

```bash
cd backend && python -m pytest platform_tests   # needs PostgreSQL
cd backend && python -m pytest                  # Phase 1 suite
cd frontend && npx vitest run --config vite.portal.config.ts
```

The sections below describe the Phase 1 standalone service (`app.main`).

---

## Gate 1 — Purpose

This release establishes the **project foundation and PDF ingestion pipeline**.

Specifically, Gate 1 delivers:

- A clean FastAPI backend structure
- PDF upload and validation endpoint
- Page-by-page text extraction using PyMuPDF
- Structured document representation (Pydantic schemas)
- Extraction quality metadata (success / partial / failed)
- Graceful error handling with clear client-facing messages
- Pytest test suite covering five core scenarios

Gate 1 contains **no AI, no LLM calls, and no literature analysis**.
Those capabilities are planned for later gates.

---

## Requirements

| Dependency        | Version  | Purpose                          |
|-------------------|----------|----------------------------------|
| Python            | 3.10+    |                                  |
| fastapi           | 0.111.0  | Web framework                    |
| uvicorn[standard] | 0.29.0   | ASGI server                      |
| pydantic          | 2.7.1    | Data validation and schemas      |
| pydantic-settings | 2.3.0    | Environment-based configuration  |
| pymupdf           | 1.24.5   | PDF text extraction              |
| python-multipart  | 0.0.9    | Multipart file upload support    |
| pytest            | 8.2.2    | Test framework                   |
| httpx             | 0.27.0   | HTTP client used by TestClient   |
| pytest-asyncio    | 0.23.7   | Async test support               |

---

## Installation

```bash
# 1. Clone the repository and enter the backend directory
cd scholarlens/backend

# 2. (Recommended) Create and activate a virtual environment
python -m venv .venv

# Windows PowerShell
.venv\Scripts\Activate.ps1

# macOS / Linux
source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Copy the example environment file
#    Edit .env if you need to change the host, port, or upload size limit
cp ../.env.example .env
```

---

## Starting the API Server

Run the following from the `backend/` directory:

```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Once running:

| URL                              | Description              |
|----------------------------------|--------------------------|
| http://127.0.0.1:8000/docs       | Swagger UI (interactive) |
| http://127.0.0.1:8000/redoc      | ReDoc documentation      |
| http://127.0.0.1:8000/health     | Health check             |

---

## API Endpoint

### `POST /api/documents/upload`

Upload a PDF file for text extraction.

**Request**

```
Content-Type: multipart/form-data

file  (required)  — PDF file to ingest
```

**Successful response — `200 OK`**

```json
{
  "filename": "sample_project.pdf",
  "page_count": 3,
  "extracted_text": "Page 1 text...\nPage 2 text...\nPage 3 text...",
  "pages": [
    { "page_number": 1, "text": "Page 1 text...", "char_count": 312, "has_text": true },
    { "page_number": 2, "text": "Page 2 text...", "char_count": 287, "has_text": true },
    { "page_number": 3, "text": "",               "char_count": 0,   "has_text": false }
  ],
  "extraction_metadata": {
    "total_pages": 3,
    "pages_with_text": 2,
    "pages_without_text": 1,
    "total_char_count": 599,
    "extraction_status": "partial"
  }
}
```

`extraction_status` values:

| Value     | Meaning                                          |
|-----------|--------------------------------------------------|
| `success` | Every page yielded extractable text              |
| `partial` | Some pages have text; one or more pages do not   |
| `failed`  | No text could be extracted from any page         |

> A `partial` or `failed` status is returned as `200 OK` with the structured
> result so the caller receives full diagnostic information.

**Error responses**

| HTTP | `error_code`        | Cause                                        |
|------|---------------------|----------------------------------------------|
| 400  | `INVALID_EXTENSION` | File does not have a `.pdf` extension        |
| 400  | `INVALID_PDF`       | File has `.pdf` extension but is not a valid PDF / is corrupted |
| 400  | `EMPTY_PDF`         | File is zero bytes, or PDF contains no pages |
| 413  | `FILE_TOO_LARGE`    | File exceeds `MAX_UPLOAD_SIZE_BYTES` (default 50 MB) |
| 500  | `INTERNAL_ERROR`    | Unexpected server error                      |

Error response body:

```json
{
  "detail": {
    "detail": "Human-readable description of the error.",
    "error_code": "INVALID_EXTENSION"
  }
}
```

**Example — curl**

```bash
curl -X POST http://127.0.0.1:8000/api/documents/upload \
     -F "file=@my_project_report.pdf"
```

---

## Running the Tests

Run the following from the `backend/` directory:

```bash
pytest
```

To see individual test names:

```bash
pytest -v
```

### Test coverage

| Test class                          | Scenario                                        |
|-------------------------------------|-------------------------------------------------|
| `TestValidPdfExtraction`            | Single-page PDF — happy path                    |
| `TestInvalidFileTypeRejected`       | Non-PDF extensions and corrupt content rejected |
| `TestEmptyAndCorruptPdfHandledGracefully` | Zero-byte and garbage files rejected cleanly |
| `TestMultiPagePdfExtraction`        | Four-page PDF — page separation verified        |
| `TestSparseTextPdfExtractionQuality`| Blank page in PDF → PARTIAL status, no crash    |

Test fixtures are small PDFs generated by
`tests/fixtures/generate_fixtures.py` using PyMuPDF.
They are committed to the repository; you do not need to regenerate them.

---

## Project Structure

```
scholarlens/
│
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI application entry point
│   │   ├── api/
│   │   │   └── documents.py         # POST /api/documents/upload router
│   │   ├── core/
│   │   │   └── config.py            # Settings loaded from .env
│   │   ├── schemas/
│   │   │   └── document.py          # Pydantic models: ExtractedDocument etc.
│   │   ├── services/
│   │   │   └── pdf_ingestion.py     # PDF extraction service (PyMuPDF)
│   │   ├── agents/                  # Reserved for future agent modules
│   │   └── utils/                   # Reserved for shared utilities
│   │
│   ├── tests/
│   │   ├── conftest.py              # Shared fixtures and TestClient
│   │   ├── test_pdf_ingestion.py    # Gate 1 test suite
│   │   └── fixtures/
│   │       ├── generate_fixtures.py # Script to regenerate test PDFs
│   │       ├── single_page.pdf
│   │       ├── multi_page.pdf
│   │       └── sparse_text.pdf
│   │
│   ├── pytest.ini
│   └── requirements.txt
│
├── data/                            # Reserved for sample documents
├── evaluation/                      # Reserved for evaluation results
├── docs/                            # Reserved for additional documentation
├── .env.example
└── README.md
```

---

## Configuration

Copy `.env.example` to `.env` and adjust as needed:

```env
APP_ENV=development
APP_HOST=127.0.0.1
APP_PORT=8000
LOG_LEVEL=INFO
MAX_UPLOAD_SIZE_BYTES=52428800   # 50 MB
```

No secrets are required for Gate 1.

---

## Current Limitations

- **Text-based PDFs only.** Scanned documents (image-only PDFs) will return
  `extraction_status: failed` or `partial`. OCR support is not included in
  Gate 1 but the ingestion service is structured so an OCR pre-processing
  step can be added without changing the public interface.

- **No semantic understanding.** The extracted text is raw; the system does
  not identify sections (Introduction, Literature Survey, etc.) yet.

- **No authentication or authorisation.** The API is open. Access control
  is not in scope for Gate 1.

- **No persistent storage.** Uploaded files and extraction results are not
  saved to disk or a database.

- **Single file per request.** Batch upload is not supported.

---

## What Is NOT Implemented (Intentionally)

The following are planned for later gates and are deliberately absent:

- Literature Survey Verification Agent
- Citation extraction and reference matching
- Paper metadata retrieval (external APIs)
- Relevance, recency, and topic coverage analysis
- Objective alignment and research-gap analysis
- Architecture Structure Verification Agent
- Architecture Modules Alignment Agent
- Scoring and recommendations engine
- Report aggregator
- Faculty dashboard and frontend UI
- Authentication / authorisation
- Database persistence
- LLM / embedding model integration

**Gate 1 is complete. Development will continue in Gate 2 — Section Identification.**
