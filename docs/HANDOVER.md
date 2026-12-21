# ReviewerLens — Coordinator Handover

**Owner:** vidhursh1627@gmail.com
**Project root:** `C:\Users\91741\Desktop\FYP\reviewerLens`
**Last PR landed:** Phase 2 PR-2 (18-table declarative schema scaffold)
**Date of this handover:** 2026-12-21

Read this file end-to-end **before touching anything** — especially §6
(baseline guard) and §7 (approved assumptions).

---

## 1. What ReviewerLens is

ReviewerLens is a Final Year Project that helps faculty review student
project reports at four review stages (**R0 → R1 → R2 → FINAL**) with
two automated agents plus a manual-review pathway:

- **Agent 1 — Literature Survey Verification.** Applicable at every
  stage. Extracts the report's literature survey and checks each cited
  reference against external APIs.
- **Agent 2 — Architecture Diagram Verification (AV).** Applicable at
  R1/R2/FINAL. Detects diagram regions in the PDF, OCRs them, and
  judges whether each labelled component is well-formed.
- **Agent 2 — Module Alignment (MA).** Applicable at R1/R2/FINAL.
  Compares the diagram's modules to the textual description.

The FastAPI backend lives in `backend/`; a Vite+React frontend sits
under `frontend/`. Phase 2 adds persistence, auth, and a workflow
database around what Phase 1 delivered as an in-memory preview API.

---

## 2. Current state (what has shipped)

| Phase | Scope | Status |
|---|---|---|
| Phase 0 | Project skeleton, fixtures, initial guard | Done — `docs/PHASE_0_REPORT.md` |
| Phase 1A | Document ingestion + Agent 1 skeleton | Done — `docs/PHASE_1A_REPORT.md` |
| Phase 1B | Review orchestrator, concurrency, graceful shutdown drain | Done — `docs/PHASE_1B_REPORT.md` |
| Phase 1C | Validation + snapshot discipline | Done — `docs/PHASE_1C_VALIDATION_REPORT.md` |
| Phase 1D | Agent 2 AV integration defect remediation + rebaseline | Done — `docs/PHASE_1D_REBASELINE_REPORT.md`, `docs/PHASE_1D_FINAL_AUDIT.md` |
| Phase 2 — design | Revisions 1 → 4.1, approved and frozen | Done — `docs/PHASE_2_DATABASE_DESIGN.md` |
| Phase 2 PR-1 | Async DB infrastructure (SQLAlchemy 2.x + asyncpg + Alembic + health check + lifespan) | Done — see §4.1 |
| Phase 2 PR-2 | 18-table declarative scaffold + enums + triggers + stage_order + seed + migration | Done — see §4.2 |
| Phase 2 PR-2.3+ | Persistence services, auth, dispatcher, reconciler, API | **NOT STARTED** |

What is explicitly **not yet implemented** (do not assume it exists):

- Repository / persistence layer on top of the ORM.
- Submission upload flow (§6.1 of the design).
- Pending-writes spool, reconciler, dispatcher (§6.4 / §6.5 / §6.6).
- Auth: policies, bootstrap CLI, refresh-token endpoints (§10).
- Any new API routes beyond `/health`, `/api/health/db`, and the
  Phase 1 `/api/reviews/preview` + agent routers.
- Any frontend changes.

---

## 3. Repository layout (orientation only)

```
reviewerLens/
├─ backend/
│  ├─ app/
│  │  ├─ core/           # Phase 1 — settings (AAD), logging
│  │  ├─ agents/         # Phase 1 agent packages (protected)
│  │  ├─ services/       # Phase 1 — PDF ingestion, literature, AV, OCR, …
│  │  ├─ review/         # Phase 1 — orchestrator, stages, aggregation
│  │  ├─ schemas/        # Phase 1 — Pydantic types
│  │  ├─ api/            # Phase 1 — documents, literature, agent1, agent2, reviews
│  │  ├─ db/             # Phase 2 PR-1 — infrastructure
│  │  │  ├─ base.py
│  │  │  ├─ config.py / engine.py / session.py / health.py / lifespan.py
│  │  │  └─ models/      # Phase 2 PR-2 — 18 ORM models
│  │  │     ├─ enums.py / types.py
│  │  │     ├─ identity.py / project.py / review.py
│  │  │     └─ feedback.py / system.py
│  │  └─ main.py         # FastAPI app (AAD)
│  ├─ alembic/
│  │  ├─ env.py          # Imports app.db.models so metadata is complete
│  │  ├─ script.py.mako
│  │  └─ versions/
│  │     └─ 0001_phase2_initial_schema.py
│  ├─ alembic.ini
│  ├─ requirements.txt   # AAD — Phase 2 deps inside phase2_pr1_dependencies
│  ├─ tests/             # pytest suite (protected under forbidden_globs)
│  │  ├─ test_phase2_pr1_db_infrastructure.py
│  │  ├─ test_phase2_pr2_schema.py
│  │  └─ … 30+ Phase 1 test files …
│  └─ .venv312/          # local venv (gitignored; see §5)
├─ frontend/             # Vite + React (not touched in Phase 2 PR-1/PR-2)
├─ docs/                 # Design docs + phase reports — this file sits here
├─ scripts/
│  ├─ compute_protected_baseline.py   # Rebaseliner — DANGEROUS (§6)
│  ├─ guard_no_existing_service_edits.py
│  └─ _protected/                     # Manifests + baseline.sig
└─ README.md
```

---

## 4. Phase 2 progress in detail

### 4.1 PR-1 — Database infrastructure

Delivered modules under `backend/app/db/`:

| File | Purpose |
|---|---|
| `base.py` | `Base` = plain SQLAlchemy 2.x `DeclarativeBase` + stable naming convention. PR-2 reverted PR-1's `MappedAsDataclass` to keep model declarations simple. |
| `config.py` | `DatabaseSettings` snapshot + `database_configured()` helper. |
| `engine.py` | Process-scoped async engine singleton. Postgres QueuePool kwargs applied only when URL starts with `postgresql+asyncpg`; SQLite/aiosqlite falls through to StaticPool. |
| `session.py` | `AsyncSessionmaker` + `get_async_session` FastAPI dependency (rollback on exception). |
| `health.py` | `check_database_health()` returns `{status, driver\|reason, latency_ms}`; never raises. |
| `lifespan.py` | `startup_database()` / `shutdown_database()`; no-op when `DATABASE_URL` is empty; idempotent. |

Alembic scaffold: `alembic.ini` (script_location=alembic, blank
`sqlalchemy.url`), `alembic/env.py` (reads URL from `app.db.config`,
targets `Base.metadata`, async-aware), `alembic/script.py.mako`.

**AAD edits (approved-additive diff) applied in PR-1** to three
previously-frozen files, inside `# phase:begin phase2_pr1_* / #
phase:end` markers:

| File | Region(s) |
|---|---|
| `backend/app/core/config.py` | `phase2_pr1_database_settings` — adds `database_url` + 7 pool/timeout/echo knobs. |
| `backend/app/main.py` | `phase2_pr1_imports`, `phase2_pr1_lifespan_startup`, `phase2_pr1_lifespan_shutdown`, `phase2_pr1_health_db_route`. |
| `backend/requirements.txt` | `phase2_pr1_dependencies` — `sqlalchemy[asyncio]`, `asyncpg`, `alembic`, `aiosqlite`. |

**New route:** `GET /api/health/db` returns `{status:"ok"|"degraded"|"down", driver|reason, latency_ms}`.

Tests: `backend/tests/test_phase2_pr1_db_infrastructure.py` — 18 tests.

### 4.2 PR-2 — 18-table declarative scaffold

All 18 tables from the approved design, as ORM models under
`backend/app/db/models/*.py`:

1. **users** (§4.1)
2. **team_members** (§4.2–4.6 + A3 — PK `(team_id, user_id)`, UNIQUE on `user_id`)
3. **teams** (§4.2–4.6 + A1/A2)
4. **faculty_scopes** (§4.2–4.6 + A4 — NULLS NOT DISTINCT UNIQUE on Postgres)
5. **projects** (§4.2–4.6 + §9.1 + A5/A6; `current_stage` FK → `stage_matrix.stage`)
6. **stage_matrix** (seeded in migration — §5.3 matrix verbatim + `order_index`)
7. **submissions** (§4.7 — `UNIQUE(storage_object_key)`, `UNIQUE(project_id, stage, attempt_no)`, `UNIQUE(project_id, stage, file_sha256)`)
8. **review_runs** (§4.8 — big six-value lifecycle/aggregate CHECK; `UNIQUE(id, stage)` for composite-FK target; `stage` immutable via trigger on Postgres)
9. **run_claims** (§4.8a — worker lease)
10. **agent1_result** (§4.10 — composite FK `(run_id, stage) → review_runs(id, stage)`)
11. **agent2_av_result** (§4.11 — same FK pattern + `diagrams_detected`)
12. **agent2_ma_result** (§4.12 — same FK pattern)
13. **findings** (§4.14 + A7/A8/A9 — enums `finding_source`, `finding_severity`; UNIQUE dedup `(run_id, source, ref_fingerprint)`)
14. **faculty_feedback** (§4.16 — XOR CHECK `(run_id XOR finding_id)`; `UNIQUE(id, finding_id)` composite-FK target; immutability trigger)
15. **corrective_actions** (§4.18 — composite FK `(feedback_id, finding_id) → faculty_feedback(id, finding_id)`; partial UNIQUE where `status='in_progress'`)
16. **audit_log** (§4.19 + A11 — polymorphic `(target_type, target_id)` + explicit FKs; append-only via BEFORE UPDATE/DELETE trigger)
17. **refresh_tokens** (§4.17 — family rotation + revocation reasons)
18. **system_bootstrap_state** (§4.20 — single-row CHECK `id=1`)

**Enums shipped (10):** `user_role`, `review_stage`, `lifecycle_status`,
`agent_run_status`, `ingestion_status`, `finding_source`,
`finding_severity`, `project_status`, `corrective_action_status`,
`revocation_reason`.

**Triggers shipped (Postgres only, inside the migration):**

| Trigger | Purpose |
|---|---|
| `chk_review_runs_stage_immutable` | §4.8 — rejects UPDATE that changes `review_runs.stage`. |
| `chk_feedback_target_immutable` | §4.16 — rejects UPDATE that changes `faculty_feedback.(run_id, finding_id)`. |
| `chk_audit_log_no_update`, `chk_audit_log_no_delete` | §4.19 / A11 — `audit_log` is append-only at the DB layer. |

**SQL helper:** `stage_order(review_stage) RETURNS integer LANGUAGE sql
STABLE` — reads `stage_matrix.order_index`. Correctness requirement
from PR-2 correction 1: `STABLE` (not `IMMUTABLE`) because it reads a
table.

**Migration:** `backend/alembic/versions/0001_phase2_initial_schema.py`
creates everything in a single revision; `downgrade()` reverses
(drops triggers, functions, tables, enum types).

Tests: `backend/tests/test_phase2_pr2_schema.py` — 28 tests covering
metadata shape, enum names, composite UNIQUEs, composite FKs,
`projects.current_stage → stage_matrix.stage`, single-row CHECK,
`alembic upgrade head` + `downgrade base` cycle against aiosqlite,
stage_matrix seed agreement with `backend/app/review/stages.py`, and
Phase 1 routes still mounted.

---

## 5. How to run / test / migrate

### Environment
- Python 3.12.10 venv: `.venv312\` at the repo root.
- Deps installed (see `backend/requirements.txt`): fastapi 0.111, pydantic 2.7, PyMuPDF 1.24, Groq SDK 0.15, sqlalchemy 2.1, asyncpg 0.32, alembic 1.20, aiosqlite 0.22.
- `DATABASE_URL` is empty by default — Phase 2 runtime paths are no-ops
  until it's set to an `postgresql+asyncpg://…` URL. Phase 1
  `/api/reviews/preview` works without a DB.

### Dev server (Phase 1 is fully functional; Phase 2 adds `/api/health/db`)

```powershell
cd C:\Users\91741\Desktop\FYP\reviewerLens\backend; ..\.venv312\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

### Tests

Full suite (expect **532 passed, 1 skipped, 7 pre-existing Tesseract errors**):

```powershell
cd C:\Users\91741\Desktop\FYP\reviewerLens\backend; ..\.venv312\Scripts\python.exe -m pytest -q
```

PR-2 scope only:

```powershell
cd C:\Users\91741\Desktop\FYP\reviewerLens\backend; ..\.venv312\Scripts\python.exe -m pytest tests\test_phase2_pr2_schema.py -v
```

### Alembic

Against SQLite (what the tests use):

```powershell
$env:DATABASE_URL = "sqlite+aiosqlite:///./scratch.db"; cd C:\Users\91741\Desktop\FYP\reviewerLens\backend; ..\.venv312\Scripts\python.exe -m alembic upgrade head
```

Against a real PostgreSQL (not yet exercised on this machine — see §9):

```powershell
$env:DATABASE_URL = "postgresql+asyncpg://<user>:<pw>@127.0.0.1:5432/reviewerlens"; cd C:\Users\91741\Desktop\FYP\reviewerLens\backend; ..\.venv312\Scripts\python.exe -m alembic upgrade head
```

The migration gates every Postgres-only block with
`if dialect.name == 'postgresql'`.

### Guard (run after every edit under protected directories)

```powershell
cd C:\Users\91741\Desktop\FYP\reviewerLens; .venv312\Scripts\python.exe scripts\guard_no_existing_service_edits.py
```

Expected green output as of this handover: `Guard OK: 158
fully-protected + 6 AAD + 27 approved-additive files`.

---

## 6. Baseline guard — **read this before any edit under protected directories**

The guard enforces that Phase 1 work isn't silently rewritten. It
protects three categories of files:

1. **Fully-protected** (listed in `scripts/_protected/paths_full.txt`):
   byte-for-byte frozen. Any edit requires owner approval + manual
   rebaseline. 158 files today.
2. **AAD** (approved-additive diff; listed in
   `scripts/_protected/paths_aad.txt` with per-file
   `allowed_regions` in `aad_regions.json`): editable only inside
   explicit `# phase:begin <name>` / `# phase:end <name>` markers.
   The guard strips those regions and must still find the pre-approval
   stripped hash. 6 files today.
3. **Approved new under forbidden dir** (listed in
   `scripts/_protected/approved_new_files.txt`): new files that live
   under a path matched by `forbidden_globs.txt` need to be explicitly
   allow-listed. 27 files today (including both Phase 2 test files).

Manifests, hashes and `baseline.sig` live in `scripts/_protected/`.
`baseline.sig = sha256(concat(paths_full.txt, paths_aad.txt,
protected_files.sha256, aad_regions.json, forbidden_globs.txt,
approved_new_files.txt, scan_excludes.txt))`.

### Forbidden globs (edit here only through the processes above)

```
backend/app/{services,agents,api,schemas,core,utils}/**/*.py
backend/tests/*.py
backend/tests/fixtures/*
backend/tests/snapshots/**
scripts/_protected/*
scripts/compute_protected_baseline.py
scripts/guard_no_existing_service_edits.py
```

Notably **`backend/app/db/**` and `backend/alembic/**` are NOT in
forbidden_globs**, so new work there does not need pre-approval —
that's where PR-1 and PR-2 landed.

### Rebaselining safely

**`scripts/compute_protected_baseline.py --force` forcibly wipes
`aad_regions.json::allowed_regions` back to `[]`**. Do not run it
after you've added new `# phase:begin` markers; you'll silently delete
the approval for them. Manual rebaseline sequence when you add or
remove protected files (used for PR-1 and PR-2):

1. Edit `aad_regions.json` to add/remove `allowed_regions`. The
   `baseline_sha256` field is the hash of the **stripped** file BEFORE
   the new markers landed — do not touch it unless the stripped form
   actually changed.
2. Edit `approved_new_files.txt` for new approved paths.
3. Recompute `scripts/_protected/protected_files.sha256` for any file
   you changed in step 1–2 that is itself in `paths_full.txt`
   (approved_new_files.txt is in that list; aad_regions.json is NOT —
   it's captured by `baseline.sig`).
4. Recompute `baseline.sig` by hashing the 7 manifest files in the
   fixed order above.
5. Run the guard — must say `Guard OK`.

The exact Python one-liner the handover author used to recompute
`baseline.sig`:

```powershell
cd C:\Users\91741\Desktop\FYP\reviewerLens; .venv312\Scripts\python.exe -c "import hashlib; from pathlib import Path; D=Path('scripts/_protected'); order=['paths_full.txt','paths_aad.txt','protected_files.sha256','aad_regions.json','forbidden_globs.txt','approved_new_files.txt','scan_excludes.txt']; h=hashlib.sha256(); [h.update((D/n).read_bytes()) for n in order]; print(h.hexdigest())"
```

### Common guard traps

- **Marker boundaries must consume the exact newlines.** The guard
  strips `allowed_regions[i].begin_marker … end_marker` exactly once
  from the file; whatever is left has to hash to `baseline_sha256`.
  Blank lines around your markers count. The PR-2 handover author
  learned this the hard way — see `scripts/_protected/aad_regions.json`
  for the shapes that work (some end_markers include `\n`, some
  `\n\n`, one begin_marker starts with `\n\n` to eat preceding blank
  lines).
- Hash `scripts/_protected/approved_new_files.txt` into
  `protected_files.sha256` whenever you add a new allow-listed file.

---

## 7. Phase 2 PR-2 approved assumptions (A1–A11)

The design doc has §4.2–4.6 (teams, team_members, faculty_scopes,
projects, stage_matrix) marked "Unchanged from Revision 2" and the
Rev 2 text isn't in the repo; likewise §4.14 (findings types), §4.16
base columns, and §4.19. The owner approved these derived definitions
on 2026-12-21:

| # | Assumption | Impact if wrong |
|---|---|---|
| A1 | `teams.created_by` is a required FK to `users.id` | If teams are system-provisioned, make nullable |
| A2 | `teams.name` is globally UNIQUE | Drop UNIQUE if names repeat across cohorts |
| A3 | A student belongs to at most one team: `UNIQUE(user_id)` on `team_members` | Drop UNIQUE if cross-team membership is legal |
| A4 | `faculty_scopes.faculty_id` role-check is app-layer only (no cross-table trigger) | Would need a trigger if DB-level enforcement required |
| A5 | `projects.title` is a separate column (not derived from team name) | Remove if unused |
| A6 | `project_status` enum: `(draft, in_review, needs_revision, approved, archived)` — only `in_review` and `needs_revision` are explicit in §9.1 | Authoritative list needed if other values are used |
| A7 | `findings.source` enum: `(agent1, agent2av, agent2ma)` | Switch to text if future agents expected |
| A8 | `findings.severity` enum: `(info, low, medium, high, critical)` | Switch to int scale or other label set if needed |
| A9 | Findings dedup scope: `UNIQUE(run_id, source, ref_fingerprint)` | Drop `source` from the key if ref_fingerprint is globally unique per run |
| A10 | `faculty_feedback.body` is `text`, cap 4096 chars | Lift cap or switch to structured JSON if needed |
| A11 | `audit_log` uses polymorphic `(target_type, target_id)` **plus** explicit FKs to `projects`, `submissions`, `review_runs` | Pure polymorphic or more explicit FKs are both options |

The two mandatory **PR-2 corrections** applied on top of A1–A11:

1. `stage_order(review_stage)` is `LANGUAGE sql STABLE` (not
   IMMUTABLE), because it reads `stage_matrix`.
2. `projects.current_stage` is FK → `stage_matrix.stage` with
   `ON DELETE RESTRICT`.

---

## 8. Design documents — pecking order

The design lives in `docs/PHASE_2_DATABASE_DESIGN.md`. **Revision 4.1
is approved and frozen.** Do not modify the design without going
through a new revision cycle. Key sections a new coordinator will hit:

| Section | Topic |
|---|---|
| §2 | What Phase 2 adds; §2.1 lists what's OUT of Phase 2 |
| §3 | ER diagram + 18-table inventory |
| §4 | Table-by-table column specs (some refer back to "Revision 2" — resolved by assumptions A1–A11 above) |
| §5 | Invariants: status↔payload, applicability matrix, cross-finding integrity, FK deletion policy |
| §6 | Persistence workflow — upload (§6.1), pending-writes spool (§6.4), dispatcher (§6.5), reconciler (§6.6) |
| §7 | Proposed module/file structure |
| §8 | API integration plan — `GET /api/review-runs/{id}` is the polling channel; `/api/reviews/preview` unchanged |
| §9 | Stage unlocking, concurrent uploads, attempt numbers (§9.1 cumulative rule — all earlier stages must be clean) |
| §10 | Security, auth, admin bootstrap (§10.3 uses `system_bootstrap_state`) |
| §11 | FastAPI lifespan ordering — `drain_active_reviews` BEFORE `engine.dispose` |
| §12 | Open decisions U1–U16 (none block the scaffold; U3/U4/U9/U10/U14/U15 block specific later PRs) |

---

## 9. Known issues and caveats

- **PostgreSQL migration not yet exercised against a live server.**
  The host machine has PG 18.6 running on `127.0.0.1:5432` but is
  password-protected; no `DATABASE_URL` is set in `backend/.env`.
  Before PR-2.3+ work, an operator should provision a db, set
  `DATABASE_URL`, and run `alembic upgrade head` once to validate the
  Postgres-only DDL paths (triggers, extensions, enums, regex CHECK,
  NULLS NOT DISTINCT, SQL function).
- **7 pre-existing test errors** in `backend/tests/test_component_grouping.py`
  caused by missing Tesseract binary on PATH. Unrelated to Phase 2.
  Install Tesseract or skip those tests if they block CI.
- **The `conftest.py` TestClient fixture does NOT enter the FastAPI
  lifespan.** It's created as `TestClient(app)` without a `with`
  block, so PR-2 tests also avoid `with TestClient(app) as client`
  to prevent poisoning the module-level orchestrator via
  `drain_active_reviews()`. If you need lifespan in a test, isolate it
  in its own test module.
- **`compute_protected_baseline.py --force` wipes aad_regions.** See
  §6; manual rebaseline is the supported workflow.
- **`Base.metadata` in `app.db.base` uses a stable naming convention.**
  Alembic autogenerate will emit named constraints matching the
  convention; don't let an IDE auto-reorder those names.

---

## 10. What the next PR should do

The design doesn't name the next sub-PR explicitly, but the natural
sequence from what has landed is:

**PR-2.3 — persistence primitives (recommended first):**

- `app/persistence/repositories/*.py` for each of the 18 tables, using
  the `get_async_session` dependency from PR-1.
- Basic CRUD helpers only — no business logic, no submission flow yet.
- Tests: each repository round-trips at least one row on SQLite.

Then, in whatever order fits the sprint:

- **PR-2.4 — submission upload flow** (§6.1): staging → file hash →
  rename → `submissions` INSERT → `review_runs` INSERT. Includes the
  advisory-lock lifecycle on a worker's dedicated connection (§4.8a).
- **PR-2.5 — report storage** (§6.1 + U3): local-disk driver first;
  decide S3/GCS later.
- **PR-2.6 — auth** (§10): refresh-token atomic rotation, bootstrap
  CLI, `is_stage_unlocked_sql` SQL mirror of
  `app/auth/policies.py::is_stage_unlocked` with a lockstep test.
- **PR-2.7 — reconciler + pending-writes worker** (§6.4 / §6.5 /
  §6.6).
- **PR-2.8+ — dispatcher, API routes** (`GET /api/review-runs/{id}`,
  faculty feedback, corrective actions).
- **PR-2.11 — close-phase rebaseline** (§12.1 R3): fold
  `backend/app/db/**`, `backend/app/persistence/**`,
  `backend/app/auth/**` into `forbidden_globs.txt`.
- **PR-2.12 — GIN index decisions** (§12.1 U1): once dashboard
  queries are inventoried.

Guard-rail reminders for the new coordinator:

- Every PR must leave the guard green.
- No new feature layers in PR-2.3+ should edit Phase 1 code. If an
  AAD edit is truly necessary, follow the PR-1 pattern: new
  `# phase:begin`/`# phase:end` block, update `aad_regions.json`
  preserving `baseline_sha256`, rebaseline.
- Do not redesign the schema. If a blocker requires a design change,
  stop and raise it with the owner — do not amend
  `docs/PHASE_2_DATABASE_DESIGN.md` unilaterally.

---

## 11. Quick "am I on track?" checklist

Before you believe PR-2 is truly green, run:

```powershell
cd C:\Users\91741\Desktop\FYP\reviewerLens; .venv312\Scripts\python.exe scripts\guard_no_existing_service_edits.py
cd C:\Users\91741\Desktop\FYP\reviewerLens\backend; ..\.venv312\Scripts\python.exe -m pytest -q
```

Expect:

- Guard: `Guard OK: 158 fully-protected + 6 AAD + 27 approved-additive files; no unexpected files under forbidden globs.`
- Pytest: `532 passed, 1 skipped, 1 warning, 7 errors` (the 7 errors are the pre-existing Tesseract env failures).

If either diverges, do not continue — read §6 and §9, then re-run.

---

## 12. Contacts

- **Owner:** vidhursh1627@gmail.com — approves design changes and
  baseline rebaselines.
- **This handover author:** Phase 2 PR-1 + PR-2 implementer.

Good luck, and keep the guard green.
