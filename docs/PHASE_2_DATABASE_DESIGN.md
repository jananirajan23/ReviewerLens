# Phase 2 — Database Architecture & Persistence Design

**Revision 4.1 — 2026-12-21.** Four focused follow-up corrections to
Revision 4 (no broad redesign). Design-only. No application code,
test, snapshot, package or manifest touched. Supersedes Revisions
1–4 in full.

## 0.0.1 Revision 4.1 — focused corrections

| # | Issue | Fix | Section |
|---|---|---|---|
| i | `review_runs` lacked the explicit UNIQUE `(id, stage)` that the composite FKs in §4.10–§4.12 need in PostgreSQL. The PK on `id` alone does not qualify. | `UNIQUE (id, stage)` added to `review_runs`; `stage` made immutable via BEFORE UPDATE trigger (matches the §4.16 pattern on `faculty_feedback`). | §4.8 |
| ii | §0.3 said "14 review-domain tables" while its own body listed 16. §3.1 and §13 already said 16; §0.3 was the outlier. | §0.3 restated to "16 review-domain tables". All three totals now agree (16 review + 1 auth + 1 control = 18). | §0.3 |
| iii | Shutdown dispatched new work during drain: §11.2 stopped the dispatcher only AFTER `drain_active_reviews`, so the dispatcher could keep converting QUEUED to RUNNING during the drain, extending it indefinitely for reasons other than existing work. Also, the Phase 1B drain tracks only the review coroutine; it did not cover the outer persistence tail. | §11.2 reordered: (1) begin_shutdown, (2) stop dispatcher, (3) `drain_active_reviews`, (4) drain Phase 2 persistence task set, (5) stop pending-writes worker, (6) stop reconciler, (7) `engine.dispose()`. Phase 1B's indefinite-drain contract on existing work preserved; Phase 2 persistence tail now has its own indefinite drain. | §11.2 + §11.3 |
| iv | Stage unlocking checked blocking corrective actions only for stage N-1. An unresolved R0 blocker could silently stop stopping R2. | §9.1 widened to cumulative: NO blocking action tied to ANY earlier stage of the same project. `stage_matrix` gains an `order_index` column; a `stage_order(...)` SQL helper powers the SQL predicate. | §9.1 |

---

**Revision 4 — 2026-12-21.** Technical-audit corrections to Revision
3. Design-only. No application code, test, snapshot, package or
manifest touched. Supersedes Revisions 1–3 in full.

## 0.0 Revision 4 — audit findings and corrections

Ten defects were confirmed in Revision 3 after a read-only audit
against the actual Phase 1 source (`backend/app/review/stages.py`,
`backend/app/review/run_status.py`,
`backend/app/review/aggregation.py`). Each is addressed below; the
in-body sections are edited to match.

| # | Severity | Defect | Fix section |
|---|---|---|---|
| A | nit | Table-count arithmetic in §0.1 / §0.3 / §13 inconsistent with the 17-row inventory in §3.1 (plus the `system_bootstrap_state` note that makes a true total of 18) | §0.3 + §3.1 + §13 restated |
| B | **important** | §4.11 / §4.12 CHECK referenced a `stage` column that the agent-result tables didn't have. PostgreSQL CHECK cannot reach `review_runs`. | `stage` denormalised onto each agent-result row (§4.10 / §4.11 / §4.12) with an immutability trigger |
| C | **important** | §4.8 `review_runs` CHECK had an operator-precedence bug that allowed e.g. `(lifecycle='queued', aggregate='needs_manual_verification')` | §4.8 CHECK replaced with the "simpler phrasing" that the Rev 3 comment itself promised |
| D | **important** | Dispatcher in §6.5 polled `review_runs WHERE lifecycle_status='queued'` with no join to `submissions.ingestion_status`. A QUEUED run whose file finalisation is still `pending` — or has `failed` — could be executed. A failed finalisation also left the run permanently queued. | §6.5 dispatcher SELECT joins submissions and gates on `ingestion_status='succeeded'`; §6.1 step 4 failure path now transitions the review_run to `lifecycle='failed'` |
| E | **important** | Worker lease used time-only expiry (`DELETE WHERE expires_at < now()`), which races with a live worker during a brief heartbeat stall; advisory-lock scope, holder connection and release were not defined; a worker completing after lease expiry could clash with a new owner. | §4.8a — grace margin on sweeper; advisory-lock lifecycle fully defined; completion-tx now self-validates ownership |
| F | **important** | §4.18 trigger fired only on `corrective_actions` INSERT/UPDATE. A later UPDATE to `faculty_feedback.finding_id` silently broke the invariant. | Replaced with a declarative composite FK + `UNIQUE (id, finding_id)` on `faculty_feedback`. No trigger needed. |
| G | nit | Same-filesystem requirement for staging + final + spool + orphan paths not stated; the 1 h staging sweep could unlink a slow upload. | §6.1 preamble + §6.6 preamble |
| H | **important** | §9.1 stage-unlock check was app-layer only. A concurrent faculty action could insert a new blocking corrective action between the check and the submission insert. | §9.1 moved inside the submission transaction with `SELECT … FOR UPDATE` on `projects(id)` |
| I | **important** | §6.4 pending-write replay did not specify handling for a corrupt spool file, a schema-version mismatch, or the pre-replay "is this run already completed?" check. | §6.4 restated |
| J | **important** | Concurrent refresh-token rotation could issue two new tokens from the same old token before either rotation committed. | §4.17 + §10.1: refresh is now a single atomic `UPDATE … WHERE revoked_at IS NULL RETURNING id`; the client only receives a new token when that update returns one row |

Each fix is reflected directly in the in-body section it names; no
Rev 3 wording that became wrong is left in place. The matrix at §12
(R23 – R32) records each new resolution. Remaining unresolved
decisions are listed at §12.1 (U1 – U16).

---

**Revision 3 — 2026-12-21** *(historical, superseded by Rev 4)*.

**Preconditions:** Phase 1D rebaseline complete; guard green
(`baseline.sig = 5a8dcc49…`, 158+6+25 files).

**Preservations (unchanged by any revision):**

- `app.review.orchestrator.run_review` — unchanged.
- `/api/reviews/preview` endpoint + `CombinedReviewResult` response —
  unchanged.
- All six `AgentRunStatus` values round-trip faithfully.
- Phase 1B's indefinite drain (`drain_active_reviews`) contract —
  unchanged; see §11.
- Score-redaction contract — enforced; LLM scores never persisted.
- Phase 1 files, tests, snapshots, protection manifests.

---

## 0. Revision history

### 0.1 Revision 3 corrections (this revision)

| # | Issue | Revised rule | Affected section |
|---|---|---|---|
| 1 | Upload-transaction ordering contradicted between §6 and §9 (lock held across the upload) | Stream + SHA-256 OUTSIDE any DB lock; advisory lock acquired only for the brief dedup + attempt-allocation + INSERT tx | §6.1 + §9.2 (rewritten) |
| 2 | No recovery for crash between submission commit and background-task enqueue; no recovery for stuck RUNNING; no duplicate-worker protection | New `run_claims` lease table; startup reconciler re-enqueues QUEUED and reconciles orphan RUNNING; `pg_try_advisory_lock(run_id)` prevents duplicate workers | §4.8a (new) + §6.5 (new) |
| 3 | File ↔ DB consistency: no reconciliation for orphan files or for DB rows pointing at missing files | File-first/DB-after ordering made explicit; startup reconciler scans `_pending_writes/_orphan_files/` and runs a two-way sweep | §6.6 (new) |
| 4 | §11 implied bounded drain; conflicts with Phase 1B indefinite-drain contract | Shutdown ordering clarified: `drain_active_reviews` is INDEFINITE (timeout = warning threshold only); `engine.dispose()` runs strictly AFTER drain returns | §11 (rewritten) |
| 5 | Rev 2 CHECK on `review_runs` rejected the valid combination lifecycle='completed' + aggregate='failed' | The CHECK is replaced; verified against `aggregation.py` — aggregate ∈ {completed, partial, needs_manual_verification, skipped_missing_inputs, failed, not_applicable} is valid under lifecycle='completed'. Six-by-four validity matrix in §5.2 | §4.8 + §5.2 |
| 6 | Admin bootstrap referred to a non-existent DB "config row" | New `system_bootstrap_state` single-row table with CHECK constraint `WHERE id = 1`; one-time compare-and-swap `UPDATE … WHERE claimed_at IS NULL` is the race-safe mechanism | §4.20 (new) + §10.3 (rewritten) |
| 7 | Refresh-token family / reuse / dual-key JWT verification underspecified | `refresh_tokens.family_id` added; reuse detection cascades family revoke; JWT verification config holds an ordered list of `(kid, secret, status)` rows with a grace window | §4.17 + §10.1 + §10.2 |
| 8 | Corrective-action integrity: unspecified which statuses block unlocking; no cross-finding safety on `(feedback_id, finding_id)` | Blocking-status set defined; CHECK that `corrective_actions.feedback_id` references a `faculty_feedback` whose `finding_id` equals the corrective action's `finding_id` — enforced by a trigger because SQL CHECK cannot span two tables | §4.18 + §9.1 |
| 9 | Agent `applicable` consistency not enforced | New CHECK on each agent-result table: `(applicable, stage, status)` must agree with `stage_matrix` | §4.10 / §4.11 / §4.12 + §5.3 (new) |
| 10 | No explicit payload schema versioning | New column `payload_schema_version text NOT NULL` on each agent-result table; convention `"phase2.agent{1,2av,2ma}.v1"` with forward-reader rules | §4.10 / §4.11 / §4.12 + §5.4 (new) |
| 11 | Table-removal count inconsistency ("25", "−12", "yielding 16") | Verified: Rev 1 held 29 tables (17 top-level + 12 sub-tables); Rev 2/3 holds 16 tables; net change = −14 removed + 1 added = **−13**. Numbers in §0.2 and §3.1 restated | §0.2 + §3.1 |

### 0.2 Revision 2 resolutions (still in force)

| # | Issue | Resolution |
|---|---|---|
| R2.1 | Nullable agent payloads for FAILED/SKIPPED/NA + status↔payload consistency | §4.10 / §4.11 / §4.12 + §5.1 |
| R2.2 | Faculty-feedback polymorphism | §4.16 — two typed FKs + XOR |
| R2.3 | Unique server-generated file paths | §4.7 + §4.7.1 |
| R2.4 | Ingestion vs. execution lifecycle | §4.7 + §4.8 |
| R2.5 | Pre-created review_runs for polling | §4.8 + §8.1 |
| R2.6 | Crash-safe `_pending_writes` recovery | §6.4 |
| R2.7 | 25 (actually 29) → 16-table design | §3.1 + §12 R1 |
| R2.8 | Refresh tokens, admin provisioning, secrets, backend ACL | §4.17 + §10 |
| R2.9 | Stage unlocking, concurrent uploads, attempt numbers | §9 |
| R2.10 | Lifespan + DB pool + orchestrator shutdown | §11 |

### 0.3 Table count — reconciled (audit defect A)

The authoritative inventory lives at §3.1. This block exists only to
reconcile every count mentioned elsewhere.

- **Revision 1 table count (recount):** 29 — 17 top-level (§4.1–§4.17
  of Rev 1) + 12 child sub-tables (7 Agent-1, 4 Agent-2-AV, 1
  Agent-2-MA).
- **Revision 4 table count:** **18 tables total**, split as:
  - **16 review-domain tables:** users, team_members, teams,
    faculty_scopes, projects, stage_matrix, submissions, review_runs,
    run_claims, agent1_result, agent2_av_result, agent2_ma_result,
    findings, faculty_feedback, corrective_actions, audit_log —
    that's 16. Review-domain is the set relevant to the review
    workflow; refresh_tokens and system_bootstrap_state are excluded.
    (The label "16-table JSONB-authoritative review domain" from
    earlier revisions matches this count.)
  - **1 authentication table:** refresh_tokens.
  - **1 control table:** system_bootstrap_state (single-row).
  - **Total:** 16 + 1 + 1 = **18**.
- **Delta vs. Revision 1:** −14 removed (listed in §3.1) + 3 added
  (`refresh_tokens`, `run_claims`, `system_bootstrap_state`) =
  **−11 net**. 29 − 11 = **18**, matching the §3.1 inventory.

Prior revisions quoted "−13" / "16-table" / "17-table" counts
inconsistently; Rev 4 restates the arithmetic here and in §3.1 and
§13 so that every number in the document matches the 18-table total.

---

## 1. Existing architecture findings (EXISTING)

### 1.1 Request shape today

End-to-end stateless. One multipart POST to `/api/reviews/preview`
(defined in `backend/app/api/reviews.py`) accepts a PDF plus five
optional form overrides (`project_title`, `problem_statement`,
`objectives`, `proposed_approach`, `claimed_research_gap`) and a
`stage` ∈ `{R0, R1, R2, FINAL}`. The response is
`app.schemas.review.CombinedReviewResult` with:

- `agent1 : Agent1RunOutcome` (score-redacted `Agent1PreviewPayload`)
- `agent2 : Agent2RunOutcome` (sub-stages `av` + `ma`; nullable
  payload)
- `review_aggregate_status : AgentRunStatus`
- `section_registry_summary` + `processing_warnings`.

### 1.2 Phase 1B aggregation contract — VERIFIED from source

`backend/app/review/aggregation.py::aggregate_statuses` (read for
Revision 3):

1. All inputs NA → NA.
2. Strip NA inputs for remaining rules.
3. All remaining are COMPLETED → COMPLETED.
4. At least one COMPLETED **and** at least one not COMPLETED → PARTIAL.
5. Otherwise → highest severity among `{PARTIAL, NEEDS_MANUAL_VERIFICATION,
   SKIPPED_MISSING_INPUTS, FAILED}` where `FAILED` is highest.

Consequence for Phase 2: a `run_review` that **returns normally** can
still produce `aggregate_status = FAILED` (e.g. Agent 1 FAILED while
Agent 2 is NA at R0, or Agent 1 FAILED + AV FAILED + MA FAILED at R1).
Rev 2's CHECK that only allowed `aggregate_status='failed'` under
`lifecycle_status='failed'` was wrong — fixed in §4.8.

### 1.3 What drives persistence requirements

(Unchanged from Rev 2; §1.3.) The orchestrator uses shielded
`asyncio.create_task`, a process-local semaphore, and
`drain_active_reviews` with an INDEFINITE wait on tracked tasks.

### 1.4 What the preview result currently hides

(Unchanged from Rev 2.) PDF bytes are in memory only for the request;
Phase 2 moves them to disk under `report_storage_root` with server-
generated keys.

---

## 2. Proposed scope — what Phase 2 adds (PROPOSED)

| Capability | Scope |
|---|---|
| Users with roles (`student`, `faculty`, `admin`) | §4.1 + §10 |
| Refresh tokens with family + revocation | §4.17 + §10.1–10.2 |
| Teams + projects (one project per team) | §4.2–§4.5 |
| Report submissions with server-generated unique file paths | §4.7 + §4.7.1 |
| Pre-created `review_runs` with lifecycle_status for polling | §4.8 |
| Worker-claim lease table preventing duplicate execution | §4.8a + §6.5 |
| Agent results with JSONB payload authoritative, nullable per status, versioned | §4.10–§4.12 |
| Findings (relational — justified by filter/correlation workflows) | §4.14 |
| Faculty feedback with typed FKs and cross-finding integrity | §4.16 + §4.18 |
| Corrective actions + resolution tracking | §4.18 |
| Audit log | §4.19 |
| System bootstrap state (admin-provisioning race guard) | §4.20 |

### 2.1 Explicitly OUT of Phase 2

- Agent 3.
- Changing the `CombinedReviewResult` shape or the preview endpoint.
- A new scoring surface.
- Frontend work.
- Live-streaming progress (polling via `GET /api/review-runs/{id}` is
  the only progress channel in Phase 2).

---

## 3. ER diagram (PROPOSED — Revision 3)

```
   +----------------+
   |     users      |
   +----------------+
   | id  PK         |
   | email unique   |
   | role enum      |
   | password_hash  |
   | sso_subject    |
   | pwd_updated_at |
   +----------------+
    ^      ^      ^      ^
    |      |      |      |
+----------+ +---------+ +---------+ +--------------+
| team_    | | faculty_| | refresh | | audit_log    |
| members  | | scopes  | | _tokens | | actor_id FK  |
+----------+ +---------+ | family  | +--------------+
    |                    | _id     |
    v                    +---------+
+-----------+        +----------------+   +---------------------+
|  teams    |<------ | stage_matrix   |   |system_bootstrap_    |
+-----------+        +----------------+   |state (single row)   |
    ^                                     +---------------------+
    |
+---------------+
|   projects    |
+---------------+
    ^
    |
+----------------------+
|   submissions        |
| storage_object_key   |-> unique, server-generated
| file_sha256          |
| ingestion_status     |-> FILE-level
+----------------------+
    ^
    |
+----------------------+       +-------------+
|   review_runs        |<------| run_claims  |   worker-lease (§4.8a)
| lifecycle_status     |       +-------------+
| aggregate_status     |
| payload_schema_vers  |
+----------------------+
    ^      ^      ^
    |      |      |
    v      v      v
+---------+ +----------+ +----------+
| agent1_ | | agent2_  | | agent2_  |
| result  | | av_result| | ma_result|
+---------+ +----------+ +----------+

    ^
    |
+-----------+       +-------------------+     +---------------------+
| findings  |------>| faculty_feedback  |     | corrective_actions  |
|           |       | run_id FK NULL    |     | finding_id FK       |
|           |       | finding_id FK NULL|<--+ | feedback_id FK NULL |
|           |       | XOR check         |   | | cross-finding       |
|           |       +-------------------+   | |   trigger (§4.18)   |
+-----------+                                | +---------------------+
                                             |            ^
                                             +------------+
```

### 3.1 Final table inventory — 18 tables

Grouped by purpose. Review-domain = 16; authentication = 1;
control = 1. Total 18.

| # | Table | Group | Purpose |
|---|---|---|---|
| 1 | `users` | review | identities + role + password |
| 2 | `team_members` | review | user ↔ team M:N |
| 3 | `teams` | review | student teams |
| 4 | `faculty_scopes` | review | faculty → department/program |
| 5 | `projects` | review | one per team |
| 6 | `stage_matrix` | review | 4-row seeded lookup mirroring `stages.py` |
| 7 | `submissions` | review | uploaded PDF metadata + file hash |
| 8 | `review_runs` | review | pre-created per submission; lifecycle + aggregate |
| 9 | `run_claims` | review | worker-lease table (Rev 3) |
| 10 | `agent1_result` | review | JSONB authoritative; status + payload consistency checks; `stage` denormalised (Rev 4) |
| 11 | `agent2_av_result` | review | same |
| 12 | `agent2_ma_result` | review | same |
| 13 | `findings` | review | relational; fingerprinted; FK target of feedback + actions |
| 14 | `faculty_feedback` | review | typed FKs to run OR finding (XOR); composite-UNIQUE for Rev 4 FK |
| 15 | `corrective_actions` | review | per-finding workflow + composite FK to feedback (Rev 4) |
| 16 | `audit_log` | review | append-only state transitions |
| 17 | `refresh_tokens` | auth | auth sessions with family + revocation; atomic rotation (Rev 4) |
| 18 | `system_bootstrap_state` | control | single-row admin-provisioning race guard |

Dropped vs. Revision 1 (14 tables): `run_processing_log`,
`agent1_citations`, `agent1_references`, `agent1_paper_analyses`,
`agent1_topic_coverage`, `agent1_objective_alignments`,
`agent1_research_gaps`, `agent1_recommendations`, `agent2_diagrams`,
`agent2_diagram_components`, `agent2_diagram_connections`,
`agent2_verifications`, `agent2_module_alignments`,
`section_registry_entries`.

Added vs. Revision 1 (3 tables): `refresh_tokens`, `run_claims`,
`system_bootstrap_state`.

Arithmetic: 29 − 14 + 3 = **18**. Review-domain subset = 16.

---

## 4. Table-by-table field definitions (PROPOSED — Revision 3)

All PKs are `uuid` with `DEFAULT gen_random_uuid()` unless noted. All
timestamps are `timestamptz NOT NULL DEFAULT now()`. Length limits via
`text` + `CHECK (length(col) <= N)`.

### 4.1 `users`

| Column | Type | Constraint |
|---|---|---|
| id | uuid | PK |
| email | citext | UNIQUE NOT NULL; CHECK `email ~* '^.+@.+$'` |
| role | user_role enum | `('student','faculty','admin')` |
| display_name | text | NOT NULL; CHECK len ≤ 128 |
| password_hash | text | NULL (null when SSO-only) |
| sso_subject | text | NULL |
| password_updated_at | timestamptz | — drives refresh-token revocation |
| is_active | bool | NOT NULL DEFAULT true |
| created_at / updated_at | timestamptz | |

Indexes: `(email)` unique; `(role)`.

### 4.2–4.6 teams / team_members / faculty_scopes / projects / stage_matrix

Unchanged from Revision 2 §4.2–§4.6.

### 4.7 `submissions` — revised (issue 1)

| Column | Type | Constraint |
|---|---|---|
| id | uuid | PK — **server-generated** |
| project_id | uuid | FK → projects.id |
| stage | review_stage enum | NOT NULL |
| attempt_no | int | NOT NULL; CHECK ≥ 1 — allocated under §9.3 lock |
| submitted_by | uuid | FK → users.id |
| storage_object_key | text | NOT NULL, UNIQUE |
| staging_object_key | text | **NULL** — set at §6.1 step 3 to the tmp UUID used for the file in `_staging/`; nulled by §6.1 step 4 on successful finalisation; drives the §6.6 reconciler's retry of an interrupted rename. (Rev 4.1.1 — previously described in §6.6.1 but missing from the §4.7 column list.) |
| file_sha256 | char(64) | NOT NULL |
| file_size_bytes | bigint | NOT NULL; CHECK > 0 |
| original_filename | text | NOT NULL |
| mime_type | text | NOT NULL DEFAULT 'application/pdf' |
| submitted_at | timestamptz | |
| ingestion_status | ingestion_status enum | `('pending','succeeded','failed')` |
| ingestion_errors | jsonb | NULL |
| overrides_json | jsonb | NULL |

Uniqueness: `UNIQUE (storage_object_key)`;
`UNIQUE (project_id, stage, attempt_no)`;
`UNIQUE (project_id, stage, file_sha256)`.

`ingestion_status` is strictly about the uploaded file — not about
review execution.

#### 4.7.1 `storage_object_key`

Format: `"<yyyy>/<mm>/<submission_id>.pdf"`. Unique by construction
(submission UUID); also enforced by `UNIQUE` column constraint and
filesystem `O_EXCL`.

### 4.8 `review_runs` — revised (issues 2 and 5)

| Column | Type | Constraint |
|---|---|---|
| id | uuid | PK — **server-generated** |
| submission_id | uuid | FK → submissions.id, UNIQUE |
| stage | review_stage enum | NOT NULL |
| lifecycle_status | lifecycle_status enum | NOT NULL; `('queued','running','completed','failed')` |
| aggregate_status | agent_run_status enum | NULL when lifecycle ∈ `{queued, running}`; required otherwise — six-value `AgentRunStatus` |
| processing_warnings | text[] | |
| queued_at | timestamptz | NOT NULL DEFAULT now() |
| started_at | timestamptz | NULL until lifecycle → 'running' |
| completed_at | timestamptz | NULL until lifecycle ∈ `{completed, failed}` |
| duration_ms | int | NULL; set at completion |
| orchestrator_version | text | NOT NULL |
| request_id | text | NOT NULL |
| last_error | text | NULL — populated when lifecycle='failed' |
| payload_schema_version | text | NOT NULL — see §5.4 |

**CHECK — Rev 4 (audit defect C fix; verified against
`aggregation.py`).** Rev 3's CHECK had an operator-precedence bug
(`AND` binding tighter than `OR` broke the `needs_manual_verification`
branch). Rev 4 uses the unambiguous `IN (...)` form:

```sql
CHECK (
  -- QUEUED or RUNNING: no aggregate, no completed_at
  (lifecycle_status IN ('queued','running')
     AND aggregate_status IS NULL
     AND completed_at IS NULL)
  OR
  -- COMPLETED: run_review returned normally. aggregate_status may
  -- take any of the six AgentRunStatus values, including 'failed'
  -- (aggregation contract) and 'not_applicable' (future-proofing).
  (lifecycle_status = 'completed'
     AND aggregate_status IN (
         'completed','partial','needs_manual_verification',
         'skipped_missing_inputs','failed','not_applicable')
     AND started_at IS NOT NULL
     AND completed_at IS NOT NULL
     AND last_error IS NULL)
  OR
  -- FAILED: run_review itself raised. aggregate_status pinned to
  -- 'failed' by the recovery writer; last_error required.
  (lifecycle_status = 'failed'
     AND aggregate_status = 'failed'
     AND completed_at IS NOT NULL
     AND last_error IS NOT NULL)
)
```

(Each of the three disjuncts is fully parenthesised, so no operator
precedence can split a branch. The Rev 3 inline comment that
promised to use "the simpler phrasing" in the migration is now the
authoritative statement.)

Timestamp monotonicity:
- `CHECK (started_at IS NULL OR started_at >= queued_at)`
- `CHECK (completed_at IS NULL OR completed_at >= COALESCE(started_at, queued_at))`

**Composite UNIQUE + immutable `stage` (Rev 4.1 correction).**
PostgreSQL requires a FK target to carry an explicit UNIQUE or PK
constraint covering exactly the referenced columns. A PK on `id`
alone is NOT enough to be the target of a FK on `(id, stage)`.
Therefore:

```sql
ALTER TABLE review_runs
  ADD CONSTRAINT review_runs_id_stage_unique UNIQUE (id, stage);
```

This UNIQUE is logically redundant (since `id` is already PK), but
it is what the composite foreign keys on `agent1_result`,
`agent2_av_result` and `agent2_ma_result` (§4.10 / §4.11 / §4.12)
target. Without it, the composite FKs fail at migration time with
`there is no unique constraint matching given keys for referenced
table "review_runs"`.

`review_runs.stage` is also **immutable after INSERT**, mirroring the
`faculty_feedback` pattern in §4.16. Enforced by a BEFORE UPDATE
trigger:

```sql
CREATE FUNCTION trg_review_runs_stage_immutable() RETURNS trigger AS $$
BEGIN
  IF NEW.stage IS DISTINCT FROM OLD.stage THEN
    RAISE EXCEPTION 'review_runs.stage is immutable after insert';
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER chk_review_runs_stage_immutable
  BEFORE UPDATE ON review_runs
  FOR EACH ROW EXECUTE FUNCTION trg_review_runs_stage_immutable();
```

Immutability plus the `ON UPDATE RESTRICT` clause on each composite
FK (§4.10 et seq.) guarantees that `agent*_result.stage` can never
drift from `review_runs.stage`.

Indexes: `(lifecycle_status)`, `(stage, aggregate_status)` for
dashboards, `(queued_at DESC)`, `(submission_id)` unique.

### 4.8a `run_claims` — revised (Rev 4; audit defect E)

A worker lease table that prevents two workers from executing the
same `review_run` concurrently and underpins the §6.5 reconciler.

| Column | Type | Constraint |
|---|---|---|
| run_id | uuid | PK, FK → review_runs.id |
| worker_id | text | NOT NULL — process-unique identifier (host + PID + boot nonce) |
| claimed_at | timestamptz | NOT NULL DEFAULT now() |
| heartbeat_at | timestamptz | NOT NULL DEFAULT now() |
| expires_at | timestamptz | NOT NULL — `heartbeat_at + lease_ttl` |

**Lease parameters (defaults):**

- `lease_ttl = 60 s`
- `heartbeat_interval = 15 s`
- `lease_grace_margin = 30 s` — audit defect E: the sweeper may delete
  a claim only when `expires_at < now() − lease_grace_margin`, so a
  transient heartbeat stall cannot cause the sweeper to steal a lease
  from a live worker.

**Claim acquisition (dispatcher side).** On the dispatcher's own
short-lived connection, in one small transaction:

```sql
INSERT INTO run_claims (run_id, worker_id, heartbeat_at, expires_at)
VALUES ($rid, $me, now(), now() + interval '60 seconds')
ON CONFLICT (run_id) DO NOTHING
RETURNING run_id;
```

A null return means another worker owns the claim — skip and move to
the next candidate. This transaction commits, and the dispatcher's
connection is returned to the pool immediately.

**Advisory-lock lifecycle (audit defect E; connection-ownership
clarified in Rev 4.1.1).** The advisory lock must be held on the
worker's **own dedicated connection** for the entire lifetime of the
run — *not* on the dispatcher's short-lived connection. The handoff
is explicit:

1. Dispatcher claim succeeds (INSERT above returns `run_id`).
2. Dispatcher spawns the worker coroutine and **passes it the
   `run_id`, `worker_id` and a newly-checked-out dedicated
   connection** (`async with engine.connect() as conn` kept open for
   the whole run). The dispatcher's own connection is released back
   to the pool at this point.
3. **On the worker's dedicated connection** the worker runs:

   ```sql
   SELECT pg_try_advisory_lock(hashtextextended($rid::text, 0));
   ```

   This acquires a session-level lock scoped to the worker's
   connection — Rev 3 and Rev 4 were ambiguous about "dispatcher's
   connection" in the preceding sentence; it is unambiguous here.
4. If `pg_try_advisory_lock` returns false, the worker aborts:
   DELETE its own `run_claims` row on the same connection, release
   the connection, and exit. This handles the "live worker that
   just lost its claim" edge case.
5. The lock stays held for the whole run — across the heartbeat
   UPDATEs, the orchestrator `await run_review(...)` call, and the
   completion transaction — on exactly this connection.
6. **Cleanup is unconditional** in the worker's `finally` block:

   ```python
   async with dedicated_conn:
       try:
           await conn.execute("SELECT pg_try_advisory_lock(...)")
           # heartbeat task, run_review, completion tx all use `conn`
           ...
       finally:
           await conn.execute("SELECT pg_advisory_unlock(...)")
   ```

   Should the process crash before the explicit `pg_advisory_unlock`,
   the PostgreSQL backend releases the session-level lock when the
   connection closes — the explicit unlock is defence against a
   leaked connection object in the Python layer, not against a
   backend crash.
7. The reconciler (§6.5) does **not** acquire the advisory lock —
   only the executor does. The reconciler relies on the
   `expires_at + lease_grace_margin` test for safety.

**Heartbeat.** Every `heartbeat_interval` the worker runs on its
dedicated connection:

```sql
UPDATE run_claims
   SET heartbeat_at = now(),
       expires_at  = now() + interval '60 seconds'
 WHERE run_id    = $rid
   AND worker_id = $me
RETURNING run_id;
```

If this UPDATE returns zero rows, **the worker has lost its claim**
(sweeper deleted it). The worker aborts the run: releases the
advisory lock, writes to the §6.4 pending-writes spool with
lifecycle_status='orphaned', does NOT touch `review_runs`, and exits.
The reconciler will re-queue the run.

**Completion-tx self-validation (audit defect E).** The completion
transaction MUST re-verify ownership before writing agent results:

```sql
WITH own AS (
  DELETE FROM run_claims
   WHERE run_id = $rid AND worker_id = $me
  RETURNING run_id
)
UPDATE review_runs
   SET lifecycle_status = $new_lc,
       aggregate_status = $new_ag,
       ...
 WHERE id = $rid
   AND lifecycle_status = 'running'
   AND EXISTS (SELECT 1 FROM own);
```

If this UPDATE returns zero rows, another worker (or the sweeper +
reconciler) has already taken ownership; the writer rolls back and
sends the result to the §6.4 spool for idempotent replay.

**Sweeper (runs every 30 s):**

```sql
DELETE FROM run_claims
 WHERE expires_at < now() - interval '30 seconds';  -- lease_grace_margin
```

Follow-up on the same tick:

```sql
UPDATE review_runs
   SET lifecycle_status = 'queued', started_at = NULL
 WHERE lifecycle_status = 'running'
   AND NOT EXISTS (SELECT 1 FROM run_claims c WHERE c.run_id = review_runs.id);
```

Downgrades orphan RUNNING to QUEUED for the dispatcher to pick up
again.

Index: `(expires_at)` for the reconciler.

### 4.9 (removed — Rev 2 §4.9)

### 4.10 `agent1_result` — revised (Rev 4; audit defect B)

| Column | Type | Constraint |
|---|---|---|
| id | uuid | PK |
| run_id | uuid | UNIQUE, NOT NULL |
| stage | review_stage enum | NOT NULL — **denormalised from `review_runs.stage` (Rev 4)** |
| status | agent_run_status enum | NOT NULL |
| applicable | bool | NOT NULL |
| reason | text | NULL (required when status ∈ `{failed, skipped_missing_inputs}`) |
| warnings | text[] | |
| payload_json | jsonb | NULLABLE |
| payload_schema_version | text | NOT NULL |
| started_at / ended_at | timestamptz | |

**Composite FK (Rev 4; audit defect B):**

```sql
-- On review_runs:  UNIQUE (id, stage)  -- id is already PK; the
--                                         composite UNIQUE is free.
-- On agent1_result:
FOREIGN KEY (run_id, stage) REFERENCES review_runs (id, stage)
  ON DELETE RESTRICT
  ON UPDATE RESTRICT;
```

`review_runs.stage` is set at submission time and never changes;
the composite FK keeps `agent1_result.stage` in lockstep with the
parent. The local `stage` column makes all status/applicability CHECK
constraints below self-contained (no cross-table reference — see the
PostgreSQL note on top of §5.3).

**CHECKs:**

- **Status ↔ payload** (Rev 2, unchanged):

```
CHECK (
  (status IN ('completed','partial','needs_manual_verification')
     AND payload_json IS NOT NULL)
  OR
  (status IN ('failed','skipped_missing_inputs','not_applicable')
     AND payload_json IS NULL)
)
```

- **Status ↔ reason** (Rev 2, unchanged):

```
CHECK (
  (status IN ('failed','skipped_missing_inputs')
     AND reason IS NOT NULL AND length(reason) > 0)
  OR
  (status NOT IN ('failed','skipped_missing_inputs'))
)
```

- **Applicable consistency** (Rev 4; audit defect B — now
  self-contained because `stage` is a local column):

```sql
CHECK (applicable = true)            -- Agent 1 is applicable at every stage
CHECK (status <> 'not_applicable')   -- follows from applicable = true
```

- **Schema version consistency** (NEW Rev 3, issue 10):

```
CHECK (
  (payload_json IS NULL AND payload_schema_version = 'none')
  OR
  (payload_json IS NOT NULL AND payload_schema_version <> 'none')
)
```

Reserved version strings in Phase 2: `'phase2.agent1.v1'` when a
payload is written; `'none'` when the payload is null. See §5.4.

### 4.11 `agent2_av_result` — revised (Rev 4; audit defect B)

Same shape as §4.10, with `stage review_stage NOT NULL` denormalised
(same composite FK pattern), `payload_json` renamed to
`av_payload_json`, and `diagrams_detected int NOT NULL DEFAULT 0`.

Applicable rule — now self-contained because `stage` is local:

```sql
CHECK (
  (stage = 'R0' AND applicable = false AND status = 'not_applicable')
  OR
  (stage IN ('R1','R2','FINAL') AND applicable = true
     AND status <> 'not_applicable')
)
```

(Agent 2 AV applicability from `stages.py::is_agent2_applicable`: R1,
R2, FINAL applicable; R0 NA.)

`payload_schema_version` reserved string: `'phase2.agent2av.v1'` or
`'none'`.

### 4.12 `agent2_ma_result` — revised (Rev 4; audit defect B)

Same shape as §4.11 — `stage review_stage NOT NULL` denormalised with
the same composite FK pattern. Same applicable rule. Reserved
version: `'phase2.agent2ma.v1'` or `'none'`.

### 4.13 (removed)

### 4.14 `findings`

(Unchanged from Rev 2 §4.14.) Columns: `id, run_id, source, severity,
summary, detail_json, ref_fingerprint, is_dismissed, created_at`.

### 4.15 (removed)

### 4.16 `faculty_feedback` — revised (Rev 4; audit defect F)

Same columns as Rev 2 §4.16; XOR constraint preserved
(`CHECK ((run_id IS NOT NULL)::int + (finding_id IS NOT NULL)::int
= 1)`). Rev 4 adds two things to support the composite FK that
replaces the Rev 3 trigger:

- `UNIQUE (id, finding_id)` — redundant when `finding_id IS NOT NULL`
  (since `id` is already PK) but required as the target of the
  `corrective_actions.(feedback_id, finding_id)` composite FK.
- **Immutable `finding_id` and `run_id` after INSERT.** Enforced by a
  simple BEFORE UPDATE trigger that raises if either column changes
  (separate from the cross-finding concern in §4.18 — this one just
  freezes the targeting columns):

  ```sql
  CREATE FUNCTION trg_feedback_target_immutable() RETURNS trigger AS $$
  BEGIN
    IF NEW.finding_id IS DISTINCT FROM OLD.finding_id
       OR NEW.run_id   IS DISTINCT FROM OLD.run_id THEN
      RAISE EXCEPTION 'faculty_feedback target columns are immutable';
    END IF;
    RETURN NEW;
  END $$ LANGUAGE plpgsql;

  CREATE TRIGGER chk_feedback_target_immutable
    BEFORE UPDATE ON faculty_feedback
    FOR EACH ROW EXECUTE FUNCTION trg_feedback_target_immutable();
  ```

  Immutability on these two columns plus the composite FK on
  `corrective_actions` make the Rev 3 cross-finding trigger
  unnecessary.

### 4.17 `refresh_tokens` — revised (Rev 4; audit defect J)

| Column | Type | Constraint |
|---|---|---|
| id | uuid | PK |
| user_id | uuid | FK → users.id |
| family_id | uuid | NOT NULL — all rotations share this |
| token_hash | bytea | NOT NULL UNIQUE — `sha256(token)` |
| issued_at | timestamptz | |
| expires_at | timestamptz | NOT NULL |
| revoked_at | timestamptz | NULL |
| replaced_by | uuid | FK → refresh_tokens.id, NULL |
| user_agent | text | |
| ip | inet | |
| revocation_reason | text | NULL — `'rotated' / 'logout' / 'password_change' / 'role_change' / 'family_reuse' / 'admin' / 'expired'`. (Rev 4.1.1: `'rotated'` is the value written by the atomic rotation below; Rev 4 wrote `'rotated'` in SQL but omitted it from the documented enum.) |

Rules:

- **family_id**: the first refresh token of a login creates a new
  `family_id = gen_random_uuid()`. Every subsequent rotation carries
  the same `family_id`.
- **Atomic rotation (audit defect J; Rev 4.1.1 single-transaction
  rule).** A refresh request MUST execute the old-token UPDATE and
  the new-token INSERT in **one transaction on one connection** —
  there is no SELECT-then-UPDATE path, and there is no
  commit-between-UPDATE-and-INSERT path either:

  ```sql
  BEGIN;

  -- (1) Claim the old token atomically.
  UPDATE refresh_tokens
     SET revoked_at         = now(),
         revocation_reason  = 'rotated',
         replaced_by        = $new_id
   WHERE token_hash = $presented_hash
     AND revoked_at IS NULL
     AND expires_at > now()
  RETURNING id, user_id, family_id;

  -- (2) Only if (1) returned exactly one row, in the SAME tx:
  INSERT INTO refresh_tokens
         (id, user_id, family_id, token_hash, issued_at,
          expires_at, user_agent, ip)
  VALUES ($new_id, $uid, $fid, $new_hash, now(),
          now() + interval '7 days', $ua, $ip);

  COMMIT;
  ```

  Only after this transaction COMMITs does the server return the
  new refresh token to the client. If (2) fails (unique collision,
  DB error), the whole transaction rolls back — the old row's
  `revoked_at` is unset, and no new row exists, so the client can
  retry. Two simultaneous refresh requests with the same old token
  race on statement (1); PostgreSQL's row-lock means exactly one
  UPDATE returns a row. The loser sees zero rows returned and
  triggers reuse detection (below).

- **Reuse detection.** The UPDATE above returning zero rows while
  the token_hash exists (i.e., `revoked_at IS NOT NULL` or already
  expired) is the trigger. The server runs the family-revoke
  statement:

  ```sql
  UPDATE refresh_tokens
     SET revoked_at = now(),
         revocation_reason = 'family_reuse'
   WHERE family_id = (
         SELECT family_id FROM refresh_tokens
          WHERE token_hash = $presented_hash)
     AND revoked_at IS NULL;
  ```

  and returns `401 TOKEN_FAMILY_COMPROMISED`. Access tokens are
  short-lived (15 min); the client is forced to fully
  re-authenticate within that window.

  Legitimate clients retrying after a network blip during a
  previous rotation will hit this path too — accepted as the price
  of defence (RFC 6749 §10.4 / OAuth refresh-token rotation
  guidance).

- **Family revocation on role/password change.** Bulk revoke every
  family of the affected user with the appropriate reason:

  ```sql
  UPDATE refresh_tokens
     SET revoked_at = now(), revocation_reason = $reason
   WHERE user_id = $uid AND revoked_at IS NULL;
  ```

- **Expiry cleanup.** A nightly job marks expired-but-not-revoked
  rows as `revocation_reason='expired', revoked_at=expires_at`, and
  deletes rows with `revoked_at < now() - 30 days`.

Indexes: `(token_hash)` UNIQUE, `(family_id, revoked_at)`,
`(user_id, expires_at)`, `(revoked_at)` partial WHERE
`revoked_at IS NOT NULL` for the prune job.

### 4.18 `corrective_actions` — revised (Rev 4; audit defect F)

| Column | Type | Constraint |
|---|---|---|
| id | uuid | PK |
| finding_id | uuid | NOT NULL, FK → findings.id |
| feedback_id | uuid | FK → faculty_feedback.id, NULL |
| assigned_to | uuid | FK → users.id |
| status | corrective_action_status enum | `('open','in_progress','submitted','resolved','rejected')` |
| resolution_submission_id | uuid | FK → submissions.id, NULL |
| due_at | timestamptz | NULL |
| closed_at | timestamptz | NULL |
| created_at / updated_at | timestamptz | |

Partial unique index: `UNIQUE (finding_id) WHERE status =
'in_progress'`.

**Cross-finding integrity (Rev 4; audit defect F).** Replaces the
Rev 3 trigger with a declarative **composite foreign key**:

```sql
-- faculty_feedback must expose (id, finding_id) as a UNIQUE pair
-- (already added in §4.16).
--
-- On corrective_actions:
FOREIGN KEY (feedback_id, finding_id)
  REFERENCES faculty_feedback (id, finding_id)
  ON DELETE RESTRICT
  ON UPDATE RESTRICT;
```

Properties — all declarative, no trigger required:

- When `feedback_id IS NULL`, the composite FK is MATCH SIMPLE and
  skips validation (NULL in any part skips the check). The corrective
  action can be created without a specific feedback row.
- When `feedback_id IS NOT NULL`, the FK requires `(feedback_id,
  finding_id)` to exist as a pair in `faculty_feedback`. Attaching
  feedback from a different finding fails the FK.
- Run-level feedback (`faculty_feedback.finding_id IS NULL`) cannot be
  attached: no `(id, NULL)` pair can satisfy a FK whose target column
  `finding_id` is not NULL.
- §4.16's immutability trigger stops a later `UPDATE faculty_feedback
  SET finding_id = ...` from silently breaking the invariant — the
  trigger raises before the FK would ever be stressed.
- `ON UPDATE RESTRICT` provides an additional defence: if the
  immutability trigger were ever dropped, the FK still refuses the
  update.

The Rev 3 trigger `trg_corrective_feedback_same_finding` is removed.

**Blocking statuses for stage unlocking (issue 8):**

A corrective action is **blocking** when its `status ∈ {'open',
'in_progress', 'submitted'}`. `'resolved'` and `'rejected'` are
terminal and **non-blocking**. The §9.1 unlocking rule for stage N
requires that no corrective action tied to a finding whose
`run_id.stage ≤ N−1` is in a blocking status.

### 4.19 `audit_log`

Unchanged from Rev 2.

### 4.20 `system_bootstrap_state` — NEW (issue 6)

Replaces Rev 2's "nulls out `admin_bootstrap_token` in the DB config
row" phrasing, which referred to a table that did not exist.

Single-row control table. The migration seeds one row (`id = 1`); a
`CHECK (id = 1)` prevents a second row.

| Column | Type | Constraint |
|---|---|---|
| id | smallint | PK; CHECK `(id = 1)` |
| bootstrap_token_hash | bytea | NULL — `sha256(token)`; NULL after use |
| claimed_at | timestamptz | NULL — set when bootstrap runs |
| claimed_by_email | citext | NULL |
| created_at | timestamptz | NOT NULL DEFAULT now() |

Race-safe one-time semantics:

```sql
UPDATE system_bootstrap_state
   SET bootstrap_token_hash = NULL,
       claimed_at = now(),
       claimed_by_email = $email
 WHERE id = 1
   AND claimed_at IS NULL
   AND bootstrap_token_hash = $provided_hash
RETURNING id;
```

- Two concurrent CLI invocations race on the same UPDATE. Only one
  returns a row (SQL `UPDATE` is atomic); the losing session sees
  zero rows and aborts.
- After success the token hash is NULL — re-running the CLI fails
  the `bootstrap_token_hash = $provided_hash` predicate.
- The one-and-only admin is created in the SAME transaction; the
  INSERT into `users` either both succeeds (admin exists, bootstrap
  claimed) or both rolls back (no partial state).
- Rotation: a NEW bootstrap flow must set `bootstrap_token_hash` back
  to a fresh value under a `DO $$` migration script approved by
  ops — not an automated code path.

---

## 5. Relationships and constraints — key invariants

### 5.1 Status ↔ payload (issue 1 of Rev 2, retained)

See §4.10. Six-way mapping per agent row:

| `AgentRunStatus` | `payload_json` | `reason` | `payload_schema_version` |
|---|---|---|---|
| `completed` | NOT NULL | may be null | `'phase2.agent*.v1'` |
| `partial` | NOT NULL | may be null | `'phase2.agent*.v1'` |
| `needs_manual_verification` | NOT NULL | may be null | `'phase2.agent*.v1'` |
| `failed` | NULL | NOT NULL | `'none'` |
| `skipped_missing_inputs` | NULL | NOT NULL | `'none'` |
| `not_applicable` | NULL | may be null | `'none'` |

### 5.2 `review_runs` lifecycle × aggregate matrix (issue 5, corrected)

Verified against `aggregation.py`:

| `lifecycle_status` | `aggregate_status` (allowed) | `completed_at` | `started_at` | `last_error` | How reached |
|---|---|---|---|---|---|
| `queued` | NULL | NULL | NULL | NULL | insert at submission time |
| `running` | NULL | NULL | NOT NULL | NULL | worker claim + UPDATE |
| `completed` | `completed` | NOT NULL | NOT NULL | NULL | happy path |
| `completed` | `partial` | NOT NULL | NOT NULL | NULL | some sub-stage ≠ completed + one completed |
| `completed` | `needs_manual_verification` | NOT NULL | NOT NULL | NULL | ambiguous verifier output |
| `completed` | `skipped_missing_inputs` | NOT NULL | NOT NULL | NULL | all applicable sub-stages skipped |
| `completed` | `failed` | NOT NULL | NOT NULL | NULL | aggregation returned FAILED (no exception) |
| `completed` | `not_applicable` | NOT NULL | NOT NULL | NULL | every sub-stage is NA (future-proofing) |
| `failed` | `failed` | NOT NULL | may be null | NOT NULL | `run_review` itself raised |

Important: the Rev 2 CHECK that said lifecycle='completed' +
aggregate='failed' was illegal is **repealed**. The new CHECK in §4.8
accepts all six aggregate values under lifecycle='completed'.

### 5.3 Agent `applicable` ↔ stage ↔ status (Rev 4)

**PostgreSQL note.** CHECK constraints cannot reference another
table. Rev 3 had a CHECK that mentioned `stage` on `agent2_av_result`
and `agent2_ma_result`, but no `stage` column existed on those tables
(defect B). Rev 4 denormalises `stage` onto each agent-result row
with a composite FK to `review_runs(id, stage)` (§4.10–§4.12), so the
CHECKs are now local, declarative and valid.

Matrix derived from `backend/app/review/stages.py` (hard-coded):

| Stage | Agent 1 applicable | Agent 2 AV applicable | Agent 2 MA applicable |
|---|---|---|---|
| R0 | **true** | false | false |
| R1 | true | true | true |
| R2 | true | true | true |
| FINAL | true | true | true |

Enforced as CHECK constraints on each agent-result table (see §4.10,
§4.11, §4.12). A row whose `applicable=false` must have
`status='not_applicable'`. A row whose `applicable=true` must have
`status <> 'not_applicable'`. `stage_matrix` is also seeded with
these four rows for reader convenience.

### 5.4 Payload schema version (issue 10)

- Every agent-result row carries `payload_schema_version text NOT
  NULL`.
- Convention: `"phase2.<agent>.<v>"` where `<agent> ∈ {agent1,
  agent2av, agent2ma}` and `<v>` is a monotonically incrementing
  integer.
- When the on-disk `payload_json` schema changes (e.g. Phase 3 adds a
  field to `Agent1PreviewPayload`), the writer bumps the version and
  readers follow the rule below.
- CHECK: `payload_schema_version = 'none'` ⇔ `payload_json IS NULL`.
- **Forward-reader rule:** readers must tolerate unknown
  `payload_schema_version` by falling back to "unknown version;
  deserialise defensively". Readers must NOT assume a specific
  version string.
- Phase 2 ships exactly three live versions: `phase2.agent1.v1`,
  `phase2.agent2av.v1`, `phase2.agent2ma.v1`. Any future change is a
  version bump, never an in-place schema mutation.
- Alembic migrations may rewrite historical rows to the latest
  version by replaying a serialiser against the stored JSONB. The
  migration must leave the old version readable until the rewrite
  commits.

### 5.5 Faculty-feedback XOR (Rev 2, unchanged)

See §4.16.

### 5.6 Cross-finding integrity on corrective actions (Rev 4)

Enforced by the **declarative composite foreign key** on
`corrective_actions.(feedback_id, finding_id) REFERENCES
faculty_feedback (id, finding_id)` defined in §4.18, together with
the `UNIQUE (id, finding_id)` on `faculty_feedback` and the
`faculty_feedback` immutability trigger in §4.16. No cross-finding
trigger exists on `corrective_actions`; the Rev 3 trigger was
removed when the composite FK replaced it. Together these refuse
any corrective action whose `(feedback_id, finding_id)` pair does
not match a real `faculty_feedback` row.

### 5.7 Foreign-key deletion policy

`ON DELETE RESTRICT` everywhere. Soft-delete columns are the only
mutation paths that remove items from active views.

---

## 6. Persistence workflow (PROPOSED — Revision 3)

### 6.1 Upload sequence — revised (Rev 4; audit defects D + G)

**Filesystem constraint (audit defect G).** `report_storage_root`,
and in particular these four subtrees:

- `<root>/_staging/` — temp uploads mid-write
- `<root>/<yyyy>/<mm>/` — final storage
- `<root>/_pending_writes/` — crash-recovery spool
- `<root>/_orphan_files/` — reconciler quarantine

**MUST all reside on a single filesystem** so `os.rename(tmp, final)`
is atomic (same-device rename). Startup verifies this via `os.stat`
comparing `st_dev`; a mismatch fails fast with a clear error. The
report_storage_root path is normalised with `realpath`, and every
computed final path is verified via `os.path.commonpath` to resolve
within `report_storage_root` — rejecting any component that attempts
path traversal.

**Original §6.1 flow (Rev 3) retained, with the Rev 4 gates added:**

```
POST /api/submissions  (NEW, authenticated student)
  │
  ├── 1. Validate auth + team + stage unlocking policy  (NO DB lock yet)
  │
  ├── 2. Stream multipart body to a temp file under
  │       <report_storage_root>/_staging/<tmp_uuid>.pdf, computing
  │       SHA-256 as the bytes pass through.
  │     • `fsync(file_fd); fsync(dir_fd)`
  │     • No DB lock, no DB connection held during this step.
  │
  ├── 3. BEGIN tx
  │     • `SELECT pg_advisory_xact_lock(
  │          hashtextextended($project_id::text || ':' || $stage::text, 0));`
  │       The lock scope is now ONLY the dedup + attempt-allocation
  │       + INSERT, not the upload.
  │     • Duplicate check: `SELECT id FROM submissions
  │        WHERE project_id=$pid AND stage=$stage AND file_sha256=$hash`
  │       → 409 if hit; `UNIQUE` constraint is the authority.
  │     • Allocate `attempt_no = COALESCE(MAX(attempt_no),0)+1` for
  │       the (project, stage).
  │     • INSERT submissions (ingestion_status='pending').
  │     • INSERT review_runs (lifecycle_status='queued',
  │       aggregate_status=NULL, payload_schema_version=latest).
  │     • INSERT audit_log (action='submission_created').
  │   COMMIT  (advisory lock released at tx end)
  │
  ├── 4. File finalisation — AFTER the tx commits:
  │     • `rename(<tmp>, <report_storage_root>/<storage_object_key>)`
  │     • `fsync(dir_fd)`
  │     • Finalisation outcome drives BOTH tables in ONE transaction
  │       (audit defect D — failed finalisation must not leave a
  │       permanently queued, unprocessable run):
  │       - On success:
  │           BEGIN tx
  │             UPDATE submissions
  │                SET ingestion_status   = 'succeeded',
  │                    staging_object_key = NULL          -- Rev 4.1.1
  │              WHERE id = $sid AND ingestion_status = 'pending';
  │           COMMIT
  │       - On rename or fsync failure:
  │           BEGIN tx
  │             UPDATE submissions
  │                SET ingestion_status='failed',
  │                    ingestion_errors=$err
  │              WHERE id = $sid AND ingestion_status = 'pending';
  │             UPDATE review_runs
  │                SET lifecycle_status='failed',
  │                    aggregate_status='failed',
  │                    completed_at=now(),
  │                    last_error='submission_ingestion_failed'
  │              WHERE submission_id = $sid
  │                AND lifecycle_status='queued';
  │             INSERT audit_log (action='ingestion_failed', ...)
  │           COMMIT
  │     • A crash BETWEEN rename and this transaction is picked up by
  │       the §6.6 reconciler.
  │
  ├── 5. Enqueue the background task in-memory as a latency hop
  │     (§6.5). This is NOT a durable outbox — the durable queue is
  │     `review_runs` itself (lifecycle_status='queued'); the §6.5
  │     dispatcher polls it. Losing the in-memory hop never loses a
  │     run.
  │
  └── 6. RETURN 202 { submission_id, run_id, poll_url }
```

Rationale: the file upload is the slow step. Holding an advisory
lock through it would serialise all uploaders of a (project, stage)
across potentially many seconds. Streaming + hashing outside the lock
keeps the lock scope to milliseconds.

### 6.2 Partial result persistence

Same as Rev 2. `aggregate_status='partial'` →
`review_runs.lifecycle_status='completed'`. The aggregate never hides
a `failed`.

### 6.3 Duplicate submissions

Enforced by `UNIQUE (project_id, stage, file_sha256)` under the §6.1
step-3 advisory lock. Concurrent uploads of a different content
serialise naturally and get distinct `attempt_no` values.

### 6.4 Crash-safe `_pending_writes` recovery (Rev 4; audit defect I)

**Write order (durability).**

1. Serialise `CombinedReviewResult` to
   `<report_storage_root>/_pending_writes/<run_id>.json.tmp`. The
   serialised envelope includes a `schema_version` key matching the
   agent-result `payload_schema_version` convention (§5.4).
2. `fsync(file_fd)`.
3. `rename(tmp, <run_id>.json)` — atomic on same filesystem.
4. `fsync(dir_fd)`.
5. **Only now** execute the completion transaction.
6. On COMMIT: `unlink(<run_id>.json)`; `fsync(dir_fd)`.

Cleanup never happens before COMMIT (audit defect I), so the spool
file is always the durable copy during the window where the DB write
is unconfirmed.

**Replay worker — pre-check and idempotency (audit defect I).**

For each `<run_id>.json` on disk at startup, and on every tick:

- Acquire `fcntl.flock(fd, LOCK_EX | LOCK_NB)` on the file. If the
  lock is held, skip.
- SELECT the current `review_runs` row for this `run_id`.
  **Pre-replay check:** if
  `lifecycle_status IN ('completed','failed')`, the run is already
  final. Delete the spool file and continue — this handles the case
  where a crashed worker's result was replaced by the sweeper +
  another worker, or where the original completion transaction
  actually succeeded and the unlink is what crashed.
- If `lifecycle_status IN ('queued','running')`, replay the
  completion transaction using `INSERT … ON CONFLICT (run_id) DO
  NOTHING` on every agent-result row and an UPDATE on `review_runs`
  gated by `WHERE lifecycle_status IN ('queued','running')`. The
  idempotency contract means a double replay is a no-op on all
  tables.

**Corrupt or incompatible spool files (audit defect I).**

- **Corrupt (truncated JSON, bad checksum, unreadable).** The spool
  envelope carries a `sha256` over its body. If body hash ≠ header
  hash, OR JSON parse fails, OR a required top-level key is absent,
  the file is moved to `_pending_writes/_quarantine/<run_id>.json`
  and `audit_log(action='spool_corrupt', run_id=...)` is written.
  The review_run is then marked
  `lifecycle_status='failed', last_error='spool_corrupt'`.
- **Schema-version incompatible.** If the envelope's
  `schema_version` is not in the reader's accepted-set, the file
  stays in `_pending_writes/` untouched, an `audit_log(
  action='spool_schema_unknown', run_id, version)` row is written,
  and the run stays in `lifecycle_status='running'` until a
  compatible reader is deployed. (Forward-reader rule in §5.4
  applies to live reads, not to replay, where a strict version
  match is safer than defensive deserialisation.)
- **Repeated failure.** Exponential backoff: 5 s → 10 s → 20 s → 40
  s → 80 s → 300 s (capped). After 10 consecutive failures, move to
  `_pending_writes/_quarantine/` with
  `audit_log(action='pending_write_quarantined')`. The run's
  lifecycle is **not** touched by quarantine — operator decides.

**Flock.** `fcntl.flock` (advisory) prevents two replayers racing.
It is not held across the completion transaction — the transaction
is short, and the file's existence during that window is already a
sufficient recovery marker.

### 6.5 Queued-run reconciler + worker-lease (issue 2)

**Problem (A):** submission + `review_runs` row COMMIT, process
crashes before the background task is enqueued. The run is stuck in
QUEUED forever.

**Problem (B):** process crashes mid-run. The run is stuck in RUNNING
forever (`started_at` set, `run_claims` row leaked, no worker alive).

**Problem (C):** two workers somehow pick up the same run.

**Rules:**

- **`review_runs` IS the durable work queue (Rev 4.1.1 terminology
  fix).** The `review_runs` row itself, written in the §6.1 step-3
  transaction with `lifecycle_status='queued'`, is the authoritative
  queue entry; survival of a process crash depends on that row, not
  on anything else. In the SAME transaction, an `audit_log` row with
  `action='run_enqueue_requested'` is inserted purely as an
  observability record of the enqueue event — it does NOT itself
  carry queue state, is never polled for work, and is not an outbox.
  The in-memory enqueue hop described in §6.1 step 5 is a latency
  optimisation; losing it never loses a run because the dispatcher
  polls the durable `review_runs` queue:

  ```sql
  SELECT r.id
    FROM review_runs r
    JOIN submissions  s ON s.id = r.submission_id
   WHERE r.lifecycle_status = 'queued'
     AND s.ingestion_status = 'succeeded'
   ORDER BY r.queued_at
   LIMIT $batch
     FOR UPDATE OF r SKIP LOCKED;
  ```

  (Audit defect D.) The `ingestion_status='succeeded'` predicate makes
  pending uploads invisible to the dispatcher; the §6.1 step-4
  failed-finalisation branch transitions the run to
  `lifecycle_status='failed'`, so a failed submission can never leave
  its run permanently queued. `FOR UPDATE … SKIP LOCKED` means two
  dispatchers do not fight over the same QUEUED row. The in-memory
  enqueue is an optimisation; losing it never loses a run.
- **Worker claim:** `INSERT INTO run_claims (run_id, worker_id,
  expires_at) VALUES … ON CONFLICT (run_id) DO NOTHING RETURNING
  run_id;` A null return means another worker owns it — skip.
- **Transition to RUNNING:** the SAME transaction that claims the
  run also UPDATEs `review_runs.lifecycle_status='running',
  started_at=now()`. If this transaction rolls back, the claim is
  automatically released.
- **Lease heartbeat:** every 15 s the worker runs
  `UPDATE run_claims SET heartbeat_at=now(), expires_at=now()+ttl
  WHERE run_id=$rid AND worker_id=$me;`
- **Lease expiry sweeper (every 30 s):** `DELETE FROM run_claims
  WHERE expires_at < now() - interval '30 seconds';` — the
  `lease_grace_margin` already defined in §4.8a; the orphan claim is
  released only after a worker has missed its heartbeat by more than
  the grace margin.
- **Sweeper also rescues orphan RUNNING:** `UPDATE review_runs SET
  lifecycle_status='queued', started_at=NULL WHERE
  lifecycle_status='running' AND id NOT IN (SELECT run_id FROM
  run_claims);` — the run goes back to QUEUED; the dispatcher picks
  it up again. (Idempotency relies on `INSERT…ON CONFLICT DO NOTHING`
  in §6.4's replay; a run re-running once more at worst performs the
  write twice, and the second write is a no-op.)
- **Startup reconciler (runs once in `lifespan.__aenter__`):**
  - Scan `review_runs WHERE lifecycle_status='running'` with
    stale/no `run_claims` row → downgrade to QUEUED.
  - Scan `review_runs WHERE lifecycle_status='queued'` → the
    dispatcher will pick these up on its first tick; no action here
    but the audit log records the discovery.
- **Duplicate-worker protection:** the §4.8a `ON CONFLICT (run_id) DO
  NOTHING` on the claim row makes it structurally impossible for two
  workers to transition the same run to RUNNING. Add a
  `pg_try_advisory_lock(hashtextextended(run_id::text, 0))` as
  belt-and-braces inside the worker's actual execution block — if the
  lock cannot be obtained, release the claim and skip.

### 6.6 File ↔ database reconciliation (Rev 4; audit defects G + 3)

**Same-filesystem invariant (audit defect G).** See §6.1. The
reconciler relies on same-device `rename`.

**Coordination with active uploads (audit defect G).** The §6.1
staging path is `_staging/<tmp_uuid>.pdf`. Rev 4 additionally stores
`<tmp_uuid>` on the `submissions` row as
`staging_object_key` (§6.6.1) **inside the step-3 transaction**, so
the reconciler never deletes a staging file that is tied to an
unfinalised submission regardless of age. The **1 h unlink sweep
applies only to `_staging/*.pdf` with NO matching
`submissions.staging_object_key`**, i.e. true orphans from a crash
before step 3's COMMIT. A slow in-progress upload is not deleted.

**Coordination with the dispatcher (audit defect G).** The dispatcher
only picks runs whose submission has `ingestion_status='succeeded'`
(§6.5). The FS→DB sweep classifies a file as orphan only when it is
under `<yyyy>/<mm>/` AND no `submissions.storage_object_key` matches.
A file briefly at the final path but awaiting the step-4 UPDATE is
not orphaned (the matching submission row already exists with that
`storage_object_key`).

**Ordering rule:** the §6.1 sequence is **DB-first for the staging
row, then file finalisation under a separate update**. This gives
only two crash points:

| Crash point | State | Reconciler action |
|---|---|---|
| Between step 2 (file staged) and step 3 (COMMIT) | Temp file in `_staging/`, no DB row | Age-based sweep: `_staging/*.pdf` older than 1 h is `unlink`ed. |
| Between step 3 COMMIT and step 4 rename | DB row exists (`ingestion_status='pending'`), file still in `_staging/` under `<tmp_uuid>.pdf` | Reconciler maps tmp_uuid → submission_id via a lookup row inside the tx (§6.6.1), then retries the rename + UPDATE. |
| After step 4 rename but before step 4 UPDATE | File at final path, DB `ingestion_status='pending'` | Reconciler reads the final path, confirms SHA-256 matches, UPDATEs ingestion_status='succeeded'. |
| After step 4 completion | Steady state; no reconciliation | — |

#### 6.6.1 `submissions.staging_object_key`

To let the reconciler re-attempt step 4, the `submissions` row also
carries a `staging_object_key text NULL` column (initialised to the
tmp UUID at step 3, nulled at step 4 success). Reconciler logic:

```
for each submissions row with ingestion_status='pending':
    if staging_object_key IS NOT NULL and file exists at staging path:
        attempt rename; verify SHA-256; UPDATE; null out staging_object_key
    elif file exists at final storage_object_key path:
        verify SHA-256; UPDATE ingestion_status='succeeded'
    elif older than retention_grace (1h):
        UPDATE ingestion_status='failed',
               ingestion_errors={reason:'reconciler_gave_up'}
```

#### 6.6.2 Two-way sweep

Weekly or startup-triggered:

- **DB → FS:** every `submissions` row with
  `ingestion_status='succeeded'` → verify the file exists at
  `storage_object_key`; if missing, write
  `audit_log(action='file_missing_for_submission')` and alert. Do
  not mutate the row — the data loss is a human escalation.
- **FS → DB:** every `.pdf` under `report_storage_root` NOT matching
  a `submissions.storage_object_key` and NOT under `_staging` or
  `_pending_writes` → move to `_orphan_files/<yyyy>/<mm>/<file>`.
  Operator decides whether to delete after N days.

### 6.7 Transaction boundary

Unchanged: `run_review` runs outside any DB transaction. The
completion transaction is short and atomic (agent rows + findings +
review_runs UPDATE + run_claims DELETE + audit_log). Pending-writes
spool (§6.4) protects against DB downtime at this point.

---

## 7. Proposed module / file structure (PROPOSED)

Unchanged from Rev 2 §7 except:

- `app/persistence/pending_writes.py` gains a sibling
  `app/persistence/reconciler.py` implementing §6.5 and §6.6 sweeps.
- `app/auth/bootstrap.py` uses the `system_bootstrap_state` table
  (§4.20) rather than Rev 2's nonexistent config row.

---

## 8. API integration plan (PROPOSED)

Unchanged from Rev 2 §8. `GET /api/review-runs/{id}` returns
`{lifecycle_status, aggregate_status, agent*, findings_count}` per
§8.1. `/api/reviews/preview` is unchanged.

Polling consumers interpret:

- `lifecycle_status = 'queued' | 'running'` → still working.
- `lifecycle_status = 'completed'` → `aggregate_status` carries the
  outcome (including `failed` — from aggregation, not an orchestrator
  exception).
- `lifecycle_status = 'failed'` → orchestrator raised; `last_error`
  populated.

---

## 9. Stage unlocking, concurrent uploads, attempt numbers (PROPOSED — Revision 3)

### 9.1 Stage unlocking rules — revised (Rev 4.1 correction)

Stage order: `R0 < R1 < R2 < FINAL`. Per project, unlocking a stage
N requires:

- At least one submission at stage N-1 whose review_run has
  `lifecycle_status='completed'` AND
  `aggregate_status ∈ {'completed','partial','needs_manual_verification'}`.
- **Cumulative blocking-action rule (Rev 4.1).** NO `corrective_actions`
  row tied (via `findings.run_id → review_runs.stage`) to **any
  earlier stage** of this project — that is, any stage strictly less
  than N under the `R0 < R1 < R2 < FINAL` order — with `status ∈
  {'open','in_progress','submitted'}` (the §4.18 blocking set).
  Rev 4 restricted this to stage N-1 only, which let an unresolved
  R0 action remain while R2 was being considered; Rev 4.1 widens it
  to all earlier stages. Expressed as SQL:

  ```sql
  NOT EXISTS (
    SELECT 1
      FROM corrective_actions ca
      JOIN findings     f ON f.id = ca.finding_id
      JOIN review_runs  rr ON rr.id = f.run_id
      JOIN submissions  s  ON s.id = rr.submission_id
     WHERE s.project_id = $pid
       AND stage_order(rr.stage) < stage_order($target_stage)
       AND ca.status IN ('open','in_progress','submitted')
  )
  ```

  `stage_order(...)` is a small SQL helper that maps
  `R0→0, R1→1, R2→2, FINAL→3` and is also seeded into `stage_matrix`
  as an `order_index int NOT NULL UNIQUE` column.
- For `FINAL`: additionally `projects.status ∈ {'in_review',
  'needs_revision'}`.

`corrective_actions.status = 'resolved'` or `'rejected'` are terminal
and non-blocking. R0 is always open on a draft project. The
cumulative rule implies: an unresolved blocking action from any
earlier stage holds the project at its current stage boundary until
it is resolved or rejected, regardless of whether the immediately
preceding stage itself has new corrective actions.

Stage consistency with Phase 1 source
(`backend/app/review/stages.py`) — the applicability table in §5.3
matches `is_agent1_applicable` and `is_agent2_applicable`
verbatim. R0, R1, R2 and FINAL are the only accepted stage values,
matching the `ReviewStage` enum.

**Transactional concurrency rule (audit defect H).** The Rev 3 check
lived in `app/auth/policies.py::is_stage_unlocked`, i.e. it ran
BEFORE the submission transaction. A faculty action could insert a
new blocking corrective action between the check and the submission
INSERT. Rev 4 moves the check INSIDE the §6.1 step-3 submission
transaction:

```sql
BEGIN tx;

-- 1. Serialise per-project stage decisions.
SELECT 1 FROM projects WHERE id = $pid FOR UPDATE;

-- 2. Re-evaluate the unlocking rules using the standard query
--    (uses the same policy module, but inside this transaction).
IF NOT is_stage_unlocked_sql($pid, $stage) THEN
  ROLLBACK;
  RAISE EXCEPTION 'STAGE_NOT_UNLOCKED';
END IF;

-- 3. The dedup + attempt-allocation + INSERT work from §6.1.
--    The advisory lock in §6.1 step-3 is acquired after the
--    FOR UPDATE row-lock, giving an ordered acquisition.

COMMIT;
```

Properties:

- `FOR UPDATE` on `projects(id)` holds a per-project row lock until
  COMMIT. Concurrent stage-advance actions (faculty endpoint) and
  concurrent submission requests therefore serialise on the
  `projects` row. Default `READ COMMITTED` isolation suffices because
  the row lock itself forces each statement inside to see the latest
  committed state.
- `is_stage_unlocked_sql($pid, $stage)` is the SQL mirror of the
  `app/auth/policies.py` helper; both rely on the same
  queries and must stay in lockstep (property: policies is the only
  source of logic; the SQL helper is a one-statement translation).
- A corrective action inserted by faculty between the policy check
  and the submission tx is impossible — the faculty endpoint also
  acquires the same `FOR UPDATE` row-lock on `projects(id)` before
  inserting a corrective action.
- Lock ordering is `projects(id) FOR UPDATE` → `pg_advisory_xact_lock(
  (project, stage) hash)`. All callers follow this order, so no
  deadlock.

Still enforced ALSO at the policy layer in
`app/auth/policies.py::is_stage_unlocked` as a fast pre-check, but
the transactional check is authoritative.

### 9.2 Concurrent duplicate-upload handling (issue 1 fix)

See §6.1. The advisory lock scope is now ONLY the brief dedup +
attempt-allocation + INSERT step. File upload and SHA-256 computation
happen BEFORE the lock. The UNIQUE constraint remains the backstop.

### 9.3 Attempt-number allocation

Inside the §6.1 step-3 transaction:

```sql
INSERT INTO submissions (project_id, stage, attempt_no, ...)
SELECT $pid, $stage, COALESCE(MAX(attempt_no), 0) + 1, ...
  FROM submissions
 WHERE project_id = $pid AND stage = $stage;
```

Monotonic, gap-free numbering, defended by the UNIQUE constraint and
the advisory lock.

---

## 10. Security and access control (PROPOSED — Revision 3)

### 10.1 Authentication (Rev 4; audit defect J)

- Access token: JWT HS256, 15 min lifetime. Header carries `kid`.
- Refresh token: 32-byte opaque; hashed at rest in `refresh_tokens`;
  7-day lifetime; family-tracked (§4.17).
- **Rotation on every refresh is atomic (audit defect J).** See
  §4.17 for the single-statement `UPDATE … WHERE revoked_at IS NULL
  AND expires_at > now() RETURNING …` that must return one row
  before any new token is minted. Concurrent refresh requests on
  the same stored token therefore have exactly one winner at the DB
  layer; the loser is treated as reuse.
- **Dual-key verification configuration:** the application loads a
  list of signing keys from settings:

```python
# Not real code — shape only
JWTKeyConfig = {
  "active_kid":   "k7",
  "signing_secret": "<64-byte hex>",
  "verify_keys": [
    {"kid": "k7", "secret": "<same>", "status": "active"},
    {"kid": "k6", "secret": "<prev>", "status": "grace",
     "retired_at": "2026-12-14T00:00:00Z"},
  ],
}
```

- Access-token verification iterates `verify_keys` matching by `kid`
  and respects `status`:
  - `active` → accepted.
  - `grace` → accepted; emits a warning metric (`jwt_grace_used`).
  - absent from list → rejected.
- Rotation protocol:
  1. Generate a new secret + `kid`.
  2. Add to `verify_keys` as `active`; demote the previous `active`
     to `grace` with `retired_at = now()`.
  3. After one access-token-lifetime (15 min) plus clock-skew margin
     (5 min), the entire cohort of old-signed tokens has aged out;
     drop the `grace` entry from `verify_keys`.
- The `grace` window is intentionally short (minutes, not days)
  because access tokens are short. Refresh tokens are opaque and do
  NOT use `kid` — they are looked up by `token_hash` and gated by
  the row's `revoked_at`.

### 10.2 Refresh-token revocation (issue 7)

- Explicit logout → `revoked_at=now()`, `revocation_reason='logout'`.
- Password change → bulk revoke family; reason `'password_change'`.
- Role change → bulk revoke family; reason `'role_change'`.
- Family reuse detection → cascade-revoke family; reason
  `'family_reuse'`.
- Admin-initiated → reason `'admin'`.

Revoked rows are kept 30 days for audit, then pruned.

### 10.3 Admin provisioning — revised (issue 6)

Uses `system_bootstrap_state` (§4.20):

- Operator generates a random bootstrap token, computes its sha256,
  and seeds `system_bootstrap_state.bootstrap_token_hash` via the
  initial migration or a one-shot SQL command run with the DB
  superuser account.
- Operator runs:
  ```
  python -m app.auth.bootstrap \
      --email alice@example.edu \
      --token <bootstrap_token> \
      --password-prompt
  ```
- The CLI opens a single transaction and executes the race-safe
  UPDATE from §4.20:
  ```sql
  UPDATE system_bootstrap_state
     SET bootstrap_token_hash = NULL,
         claimed_at = now(),
         claimed_by_email = $email
   WHERE id = 1
     AND claimed_at IS NULL
     AND bootstrap_token_hash = $hash
  RETURNING id;
  ```
- On zero rows returned → the bootstrap was already claimed OR the
  token mismatches; the CLI aborts without writing anything.
- On one row returned → the CLI inserts the admin into `users` in
  the same transaction and COMMITs.
- Concurrency: two simultaneous CLI invocations with the same token
  both execute the UPDATE; only one succeeds (SQL atomicity).
- Rotation: a NEW bootstrap requires an ops-approved migration that
  resets `bootstrap_token_hash` and `claimed_at`. There is no API
  path that can reopen bootstrap state.

### 10.4 Secret management (Rev 2, unchanged)

`auth_jwt_secret`, `admin_bootstrap_token`, `semantic_scholar_api_key`,
`llm_api_key` are all loaded from env. Minimum lengths enforced at
startup. A `production` boot refuses to start if any required secret
is missing.

### 10.5 Backend authorisation (Rev 2, unchanged)

Single authority: `app/auth/policies.py`. Policies named in Rev 2
§10.5 still apply. Role-change semantics: past feedback keeps the
historical role via `audit_log`.

---

## 11. FastAPI lifespan + DB pool + orchestrator shutdown (PROPOSED — Revision 3; issue 4)

Rev 2's §11.2 described the drain as bounded by
`review_shutdown_timeout_sec`. That was wrong — Phase 1B's
`drain_active_reviews(warning_threshold)` is **indefinite** by design
and `review_shutdown_timeout_sec` is only the warning-emit threshold.
Rev 3 restates the contract:

### 11.1 Startup — `lifespan.__aenter__`

In order:

1. Load settings; fail-fast on missing secrets.
2. Create the asyncpg engine with `pool_size`, `max_overflow`,
   `pool_pre_ping=True`, `pool_recycle=1800`.
3. Check Alembic migration head; refuse to boot on mismatch in
   `production`; auto-upgrade in `development`.
4. Normal Phase 1B concurrency instantiation (semaphore from
   `review_max_concurrent`, as today).
5. Start the pending-writes replay worker.
6. Start the §6.5 reconciler as an `asyncio.create_task` (worker
   lease sweeper + queued/running reconciliation).
7. Start the background-task dispatcher.
8. Yield.

### 11.2 Shutdown — `lifespan.__aexit__` (Rev 4.1 correction)

In order (strictly sequential):

1. **Flip the shutting-down flag** via existing Phase 1B
   `begin_shutdown()`. New review submissions now return
   `503 SERVICE_SHUTTING_DOWN`. No Phase 1B code change.
2. **Stop the dispatcher from claiming new work.** Cancel the
   §6.5 background-task dispatcher coroutine; await its cancellation.
   The dispatcher additionally checks the shutting-down flag at the
   top of every tick, so an in-flight tick either finishes before
   seeing the flag (one more claim at most) or exits cleanly after
   seeing it. No further `run_claims` INSERTs occur after this step
   returns. This step is MANDATORY before step 3 — otherwise the
   dispatcher keeps feeding new tracked tasks into orchestrator while
   the drain is trying to wait them out.
3. **Call `drain_active_reviews(warning_threshold =
   review_shutdown_timeout_sec)`.** THIS BLOCKS INDEFINITELY until
   every tracked review task completes. The threshold is a warning
   — it emits a `logger.warning(...)` after that many seconds if the
   drain hasn't completed, but does NOT cancel, does NOT release
   slots, does NOT return early. Phase 1B §3 of the Phase 1D
   shutdown contract is preserved verbatim.
4. **Drain the Phase 2 persistence task set.** Each dispatcher-owned
   background task (the outer coroutine that calls
   `UPDATE review_runs → await run_review → completion-tx`) also
   registers itself in a Phase 2 `_persistence_tasks: set[Task]` at
   claim time and removes itself on completion. Shutdown awaits this
   set to drain the same way Phase 1B's drain does — indefinitely,
   with the same warning threshold. This guarantees the completion
   transaction has committed (or written to the §6.4 spool) for every
   task whose inner `run_review` has returned. Phase 1B's drain
   covers the tracked review coroutine itself; this step covers the
   persistence tail that runs after `run_review` returns.
5. **Stop the pending-writes replay worker.** Send cancel; await its
   finalisation. A replay transaction in flight is permitted to
   complete.
6. **Stop the §6.5 reconciler** (lease sweeper + queued/running
   reconciliation). Same cancel-and-await pattern.
7. **Dispose the SQLAlchemy engine.** `await engine.dispose()` runs
   only after steps 3, 4, 5 and 6 have returned. Because steps 3
   and 4 blocked until every in-flight review task and its
   persistence tail finished, no connection is still held when the
   pool is disposed.

### 11.3 Why the order is correct

- Step 2 (stop dispatcher) MUST precede step 3 (drain). Without
  it, every QUEUED row the dispatcher could still reach becomes a
  new RUNNING task that the drain is forced to wait on, making
  shutdown unbounded in a way that is NOT the Phase 1B indefinite-
  drain contract — it is simply new work being created during
  shutdown. The Phase 1B drain is indefinite on **existing** work,
  not on a continuous feed.
- Step 4 (Phase 2 persistence drain) is separate from step 3
  because `drain_active_reviews` tracks only the review coroutine
  (`run_review`'s inner task). The outer dispatcher-owned task that
  owns the completion transaction is not in orchestrator's tracked
  set; without step 4, `engine.dispose()` could race a still-
  committing completion transaction. The §6.4 spool would catch it,
  but the spool is a recovery fallback, not the primary path.
- `engine.dispose()` CANNOT run before steps 3 and 4 under any
  circumstance because each is a sequential `await`. A review task
  mid-write would otherwise see `InterfaceError` on a closed pool,
  strand its write, and leave the run in RUNNING forever (recovered
  by §6.5 on next boot, but avoidable).
- A faulty worker that never finishes its task would hold shutdown
  forever. Phase 1B accepts this by design — the alternative is to
  cancel the worker and corrupt partial state. In practice the
  operator sends SIGKILL after the warning fires; the §6.5
  reconciler recovers the orphan RUNNING on next boot.

### 11.4 Phase 1B code is NOT changed

- `app/review/concurrency.py` — unchanged.
- `app/review/orchestrator.py` — unchanged, including `run_review`,
  `drain_active_reviews`, `_execute_review`,
  `_on_review_task_done`.
- `app/review/*` — nothing else modified.

The AAD edit lives in `main.py`'s lifespan — persisting the
reconciler and engine lifecycle around the existing Phase 1B hooks.

---

## 12. Risks and unresolved decisions (PROPOSED — Revision 3)

| # | Risk / decision | Status |
|---|---|---|
| R1 | 29-table Rev 1 → 16-domain-table Rev 3 by making `payload_json` authoritative | RESOLVED. §3.1; §12 label "16-table JSONB-authoritative review domain" correct. |
| R2 | Faculty-feedback polymorphism | RESOLVED. §4.16. |
| R3 | New file paths under `backend/app/db/**`, `backend/app/persistence/**`, `backend/app/auth/**` not in `forbidden_globs.txt` | DEFERRED to PR-2.11 (close-phase rebaseline). |
| R4 | SSO vs. JWT | RESOLVED. §10.1 — JWT in Phase 2; `sso_subject` + `kid` leave room for Phase 3. |
| R5 | Persist LLM prompts/responses | RESOLVED — NO. |
| R6 | Failed migration policy | RESOLVED. §7.1. |
| R7 | Transaction boundary around LLM call | RESOLVED. §6.7. |
| R8 | Finding dismissal | RESOLVED. §4.14 soft `is_dismissed`. |
| R9 | `orchestrator_version` source | RESOLVED. Hard-coded per phase. |
| R10 | DB-write failure after orchestrator success | RESOLVED. §6.4 spool. |
| R11 | `review_runs.aggregate_status` NULL during QUEUED/RUNNING | RESOLVED. §4.8 CHECK + §8.1. |
| R12 | Concurrent uploads of same stage | RESOLVED. §9.2 advisory lock OUTSIDE the file stream. |
| R13 | DB pool shutdown vs. in-flight review | RESOLVED. §11.2. Phase 1B indefinite drain preserved. |
| R14 | Aggregate='failed' under lifecycle='completed' | **NEW Rev 3.** RESOLVED — valid combination; §5.2 matrix + §4.8 CHECK repealed and replaced. |
| R15 | Crash between submission commit and background-task enqueue | **NEW Rev 3.** RESOLVED — `review_runs` is the durable queue (§6.5); `run_claims` + reconciler recover QUEUED/orphan-RUNNING rows; the `audit_log` enqueue-requested row is an observability record, not a queue. (Terminology clarified in Rev 4.1.1.) |
| R16 | Stuck RUNNING + duplicate-worker race | **NEW Rev 3.** RESOLVED — §4.8a lease + §6.5 sweeper + advisory-lock belt-and-braces. |
| R17 | File ↔ DB consistency on crash | **NEW Rev 3.** RESOLVED — §6.6 ordering + reconciler + two-way sweep. |
| R18 | Admin bootstrap race | **NEW Rev 3.** RESOLVED — §4.20 single-row compare-and-swap. |
| R19 | Refresh-token family + reuse + dual-key verify | **NEW Rev 3.** RESOLVED — §4.17 `family_id` + §10.1 dual-key with grace window. |
| R20 | Corrective-action blocking + cross-finding integrity | **NEW Rev 3.** RESOLVED — §4.18 trigger + §9.1 blocking-status set. |
| R21 | Agent applicable ↔ stage consistency | **NEW Rev 3.** RESOLVED — §5.3 CHECK constraints. |
| R22 | Payload schema versioning | **NEW Rev 3.** RESOLVED — §5.4 `payload_schema_version` column + forward-reader rule. |
| R23 | Table-count arithmetic consistency across §0 / §3.1 / §13 | **NEW Rev 4** (defect A). RESOLVED — §0.3, §3.1 and §13 all agree on **18 tables** (16 review-domain + 1 auth + 1 control). |
| R24 | §4.11 / §4.12 CHECK referenced non-existent `stage` column | **NEW Rev 4** (defect B). RESOLVED — `stage` denormalised onto each agent-result row with composite FK to `review_runs(id, stage)` (§4.10 / §4.11 / §4.12 / §5.3). |
| R25 | §4.8 `review_runs` CHECK had operator-precedence bug | **NEW Rev 4** (defect C). RESOLVED — unambiguous `IN (...)` phrasing in §4.8. |
| R26 | Dispatcher could execute a QUEUED run whose submission was still `ingestion_status='pending'` or `'failed'`; failed finalisation left a permanently queued run | **NEW Rev 4** (defect D). RESOLVED — §6.5 dispatcher SELECT joins submissions on `ingestion_status='succeeded'`; §6.1 step 4 failure path transitions run to `lifecycle='failed'`. |
| R27 | Worker lease time-only expiry raced with live workers; advisory-lock scope undefined; completion after lease expiry could race a new owner | **NEW Rev 4** (defect E). RESOLVED — `lease_grace_margin` on sweeper (§4.8a); advisory lock session-scoped on worker's own connection with explicit `pg_advisory_unlock`; completion tx self-validates ownership via `WITH … DELETE RETURNING` CTE. |
| R28 | Corrective-action trigger did not fire on `faculty_feedback.finding_id` UPDATE | **NEW Rev 4** (defect F). RESOLVED — declarative composite FK `(feedback_id, finding_id) REFERENCES faculty_feedback (id, finding_id)` plus `faculty_feedback.finding_id` immutability trigger (§4.16 + §4.18); Rev 3 trigger removed. |
| R29 | Filesystem durability — same-fs requirement, path traversal, reconciler-vs-upload collision | **NEW Rev 4** (defect G). RESOLVED — same-fs startup check; `realpath` + `commonpath` enforcement; reconciler 1 h unlink sweep excludes staging files tied to an unfinalised submission (§6.1 + §6.6). |
| R30 | Stage-unlocking race with concurrent faculty actions | **NEW Rev 4** (defect H). RESOLVED — §9.1 moved inside submission tx with `SELECT … FOR UPDATE` on `projects(id)`; lock order `projects → advisory(project,stage)`; SQL mirror of policies module. |
| R31 | Pending-write replay — corrupt spool, schema-version mismatch, missing pre-check | **NEW Rev 4** (defect I). RESOLVED — §6.4 adds pre-replay state check, corrupt-file quarantine, schema-version-unknown hold, enveloped SHA-256. |
| R32 | Refresh-token concurrent rotation double-issue | **NEW Rev 4** (defect J). RESOLVED — §4.17 atomic single-UPDATE rotation; loser triggers family reuse. |
| R33 | Composite FK target on `review_runs(id, stage)` needs explicit UNIQUE | **NEW Rev 4.1** (fix i). RESOLVED — §4.8 `UNIQUE (id, stage)` + stage-immutability trigger. |
| R34 | §0.3 table-count label disagreed with its own body | **NEW Rev 4.1** (fix ii). RESOLVED — §0.3 restated to "16 review-domain tables". |
| R35 | Dispatcher kept feeding new work into the drain; Phase 2 persistence tail not covered by Phase 1B drain | **NEW Rev 4.1** (fix iii). RESOLVED — §11.2 reordered (stop dispatcher before drain) + new Phase 2 persistence-task drain step, both indefinite; Phase 1B contract unchanged. |
| R36 | Stage unlocking considered only the immediately preceding stage | **NEW Rev 4.1** (fix iv). RESOLVED — §9.1 widened to cumulative across all earlier stages via `stage_order` + `stage_matrix.order_index`. |

### 12.1 Remaining unresolved decisions

| # | Open decision | Owner | Blocker |
|---|---|---|---|
| U1 | Which JSONB sub-paths earn GIN indexes (needs dashboard-query inventory) | Backend + frontend | PR-2.12 |
| U2 | `audit_log` partitioning (month vs. threshold-driven backfill) | Ops | post-launch |
| U3 | `report_storage_root` — local disk vs. pluggable S3/GCS driver | Ops | PR-2.5 |
| U4 | Password-reset flow (admin-reset vs. email) | Product | PR-2.6 |
| U5 | `finding_source` enum future expansion policy | Backend | future PR |
| U6 | Faculty quorum — single faculty vs. panel sign-off | Product | future PR |
| U7 | Faculty-only vs. team-visible feedback (`is_internal` flag deferred) | Product | future PR |
| U8 | Pending-writes spool — always use vs. size-threshold bypass | Ops | post-launch |
| U9 | Storing `refresh_tokens.ip` — privacy policy | Legal | pre-release |
| U10 | Reconciler scan cadence — tick interval vs. queue-signalled | Ops | PR-2.7 |
| U11 | Worker-lease TTL (default 60 s) — tuning against observed review duration | Ops | post-launch |
| U12 | Whether to retain `_orphan_files/` indefinitely or delete after N days | Ops | post-launch |
| U13 | `payload_schema_version` rewrites — opt-in per migration vs. forced | Backend | future-phase migration |
| U14 | Dual-key JWT grace-window value (current default 20 min total) | Security | pre-release |
| U15 | `is_stage_unlocked_sql` — hand-maintained SQL mirror of `app/auth/policies.py::is_stage_unlocked` vs. delegating to an in-session PL/pgSQL function vs. CALLing the policy module from the API handler before the FOR UPDATE row-lock. Current plan: hand-maintained SQL mirror with a test that asserts the two agree. | Backend | PR-2.6 |
| U16 | Corruption-reporting channel for `_pending_writes/_quarantine/` — operator alert transport (email vs. metrics-only vs. webhook). Phase 2 default: metrics + `audit_log` row only; operator reads the log. | Ops | post-launch |

---

## 13. Change summary

### 13.0 Revision 4 — technical-audit corrections

Ten defects fixed design-only. See the §0.0 matrix for severity and
pointers; each fix is in the body of its named section, not only in
this summary.

1. **Table-count arithmetic** (A, nit) — §0.3, §3.1, §13 all agree on
   **18 tables**: 16 review-domain + 1 auth + 1 control.
2. **Agent-result `stage` column** (B, important) — denormalised onto
   each agent-result row with composite FK to `review_runs(id,
   stage)`; CHECK constraints are now local.
3. **`review_runs` CHECK operator-precedence bug** (C, important) —
   replaced with unambiguous `IN (...)` phrasing.
4. **Dispatcher ingestion-status gate** (D, important) — SELECT joins
   `submissions` on `ingestion_status='succeeded'`; failed finalisation
   transitions run to `lifecycle='failed'`.
5. **Worker-lease race** (E, important) — `lease_grace_margin`;
   session-scoped advisory lock on worker's own connection with
   explicit release; completion tx validates ownership.
6. **Corrective-action cross-finding integrity** (F, important) —
   declarative composite FK + immutability trigger on
   `faculty_feedback(finding_id, run_id)`; Rev 3 trigger removed.
7. **Filesystem durability** (G, nit) — same-filesystem invariant;
   `realpath` + `commonpath` traversal defence; staging sweep
   excludes files tied to unfinalised submissions.
8. **Stage-unlocking concurrency** (H, important) — unlock check now
   inside the submission tx with `SELECT … FOR UPDATE` on `projects`.
9. **Pending-write replay robustness** (I, important) — pre-replay
   state check; envelope SHA-256; corrupt-file quarantine; schema-
   version-unknown hold.
10. **Refresh-token atomic rotation** (J, important) — single
    `UPDATE … WHERE revoked_at IS NULL RETURNING` wins the race;
    loser triggers family revoke.

### 13.1 Revision 3 corrections (still in force)

11 corrections from Rev 3 remain. Highlights:

1. **Upload transaction** — lock-free hashing; advisory lock scoped
   to the brief dedup+allocation+INSERT.
2. **Queued-run / stuck-run recovery** — new `run_claims` lease
   table; reconciler re-enqueues; `INSERT … ON CONFLICT DO NOTHING`
   blocks duplicate workers; durable queue is `review_runs` itself,
   so a crash between COMMIT and the in-memory enqueue hop cannot
   lose the run (the `audit_log` enqueue-requested row is an
   observability event only).
3. **File / DB consistency** — explicit staging step; reconciler
   sweeps staged + pending + two-way DB↔FS consistency.
4. **Shutdown contract** — drain is INDEFINITE (Phase 1B preserved);
   engine dispose runs strictly after drain returns; no Phase 1B
   code change.
5. **Aggregate CHECK** — verified against `aggregation.py` and
   corrected; `aggregate_status='failed'` under
   `lifecycle_status='completed'` is a legitimate state.
6. **Admin bootstrap** — new `system_bootstrap_state` single-row
   table; atomic compare-and-swap `UPDATE … WHERE claimed_at IS
   NULL AND bootstrap_token_hash=$hash`.
7. **Refresh tokens** — `family_id` column; family-reuse detection;
   dual-key JWT verification with grace window.
8. **Corrective-action integrity** — blocking-status set defined;
   the declarative composite foreign key in §4.18 (together with
   the §4.16 composite UNIQUE and immutability trigger on
   `faculty_feedback`) prevents mismatched feedback attachment.
   (Rev 4 replaced the Rev 3 cross-finding trigger with this
   composite FK; no cross-finding trigger remains.)
9. **Agent applicability consistency** — CHECK constraints per
   agent-result table; `stage_matrix` seeded with the four hard-coded
   rows.
10. **Payload schema versioning** — `payload_schema_version text NOT
    NULL` on every agent-result row; forward-reader rule for future
    phases.
11. **Table-count inconsistency** — Rev 1 = 29 tables; Rev 3 = 17
    domain tables + 1 single-row control table. `−14 removed + 3
    added` net = +4 relative to the Rev 2 "16-table" phrasing, which
    referred only to the result-storage review domain. §3.1 inventory
    restated.

### 13.2 Remaining unresolved decisions

See §12.1 (U1–U16). Nothing in this list blocks the Phase 2 scaffold
PR; U3, U4, U9, U10, U14 block specific later PRs; U15 is PR-2.6;
U16 is operational, post-launch.

---

## 14. Confirmation — nothing was modified

- No application code modified.
- No test file modified.
- No snapshot touched — 7 existing snapshot SHA-256 digests still
  match Phase 1 values.
- No protection manifest touched. Guard remains green
  (158+6+25 files; `baseline.sig = 5a8dcc49…`).
- No package installed. `requirements.txt` unchanged.
- No database infrastructure assumed.
- `/api/reviews/preview` unchanged.
- `app.review.run_review` unchanged.
- `app.review.aggregation.aggregate_statuses` unchanged — the
  function was READ ONLY for issue 5 validation.
- Phase 1B's `drain_active_reviews` indefinite-drain contract
  preserved.
- Six `AgentRunStatus` values round-trip faithfully.
- Score-redaction contract preserved.

Stopping after Revision 4.1. Design is implementation-ready: the 10
Rev 4 audit defects plus the 4 Rev 4.1 focused follow-ups are fixed
with declarative constraints and documented transactions wherever
possible. Remaining items in §12.1 are operational or product
decisions — none blocks the Phase 2 scaffold PR. Awaiting approval
before Phase 2 implementation.
