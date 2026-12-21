# Safeguards — final addendum to the Phase 0 specification

Three safeguards added before Phase 0 implementation.

---

## 1. `_sequence.value` increments are DB-enforced

The `_sequence` table allocates the monotonic `sequence_number` used by
`issue_lineage_events` (and reusable by any later event table). The invariant
must hold even when SQL is executed directly, not just through the Python
helper. A trigger enforces strictly +1 per UPDATE, in both SQLite and
PostgreSQL.

### 1.1 SQLite

```sql
CREATE TABLE _sequence (
    name  TEXT PRIMARY KEY,
    value BIGINT NOT NULL CHECK (value >= 0)
);

-- The only legitimate transition on `value` is +1.
CREATE TRIGGER sequence_value_strictly_incrementing
BEFORE UPDATE OF value ON _sequence
WHEN NEW.value <> OLD.value + 1
BEGIN
    SELECT RAISE(ABORT, '_sequence.value must advance by exactly 1');
END;

-- Nothing else about a row changes.
CREATE TRIGGER sequence_name_immutable
BEFORE UPDATE OF name ON _sequence
WHEN NEW.name <> OLD.name
BEGIN
    SELECT RAISE(ABORT, '_sequence.name is immutable');
END;

-- Rows are not deleted (keeps the global counter total).
CREATE TRIGGER sequence_no_delete
BEFORE DELETE ON _sequence
BEGIN
    SELECT RAISE(ABORT, '_sequence rows are permanent');
END;
```

### 1.2 PostgreSQL

```sql
CREATE TABLE _sequence (
    name  TEXT PRIMARY KEY,
    value BIGINT NOT NULL CHECK (value >= 0)
);

CREATE OR REPLACE FUNCTION _sequence_guard()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.name IS DISTINCT FROM OLD.name THEN
        RAISE EXCEPTION '_sequence.name is immutable';
    END IF;
    IF NEW.value <> OLD.value + 1 THEN
        RAISE EXCEPTION '_sequence.value must advance by exactly 1 (OLD=%, NEW=%)',
            OLD.value, NEW.value;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER sequence_guard
BEFORE UPDATE ON _sequence
FOR EACH ROW EXECUTE FUNCTION _sequence_guard();

CREATE TRIGGER sequence_no_delete
BEFORE DELETE ON _sequence
FOR EACH ROW EXECUTE FUNCTION rl_raise_immutable();
```

### 1.3 Allocation (unchanged interface)

```sql
UPDATE _sequence
SET    value = value + 1
WHERE  name  = 'issue_lineage_events'
RETURNING value;
```

Executed inside the same transaction as the lineage insert (§2 below). A
rogue `UPDATE _sequence SET value = value + 10` is rejected by the trigger; a
backfill script that wants to skip ahead must do it one row at a time, which
is deliberate.

### 1.4 Tests

```
test_sequence_increments_by_one_through_helper
test_sequence_direct_sql_plus_one_accepted
test_sequence_direct_sql_plus_two_rejected        # ABORT / EXCEPTION
test_sequence_direct_sql_minus_one_rejected
test_sequence_direct_sql_same_value_rejected
test_sequence_name_cannot_be_renamed
test_sequence_row_cannot_be_deleted
test_multiple_sequences_independent                # two names advance apart
```

---

## 2. `issues.canonical_issue_id` cannot change outside the lineage log

The derived pointer `issues.canonical_issue_id` must only move in step with an
`issue_lineage_events` row written in the same transaction. Direct ORM or SQL
updates that bypass the event log are rejected at the database level.

### 2.1 Session-local intent flag

Every supported engine exposes a per-connection temp table:

| Engine | Mechanism |
|---|---|
| SQLite | `CREATE TEMP TABLE IF NOT EXISTS _lineage_intent(issue_id TEXT PRIMARY KEY);` |
| PostgreSQL | `CREATE TEMP TABLE IF NOT EXISTS _lineage_intent(issue_id TEXT PRIMARY KEY) ON COMMIT DROP;` |

`apply_lineage_event()` inserts the alias id into `_lineage_intent` BEFORE it
updates `issues.canonical_issue_id`. The trigger on `issues` checks that this
row exists; without it the update fails.

### 2.2 Trigger — SQLite

```sql
CREATE TRIGGER issues_canonical_bypass_block
BEFORE UPDATE OF canonical_issue_id ON issues
WHEN NEW.canonical_issue_id IS NOT OLD.canonical_issue_id
 AND NOT EXISTS (SELECT 1 FROM temp._lineage_intent WHERE issue_id = NEW.id)
BEGIN
    SELECT RAISE(ABORT,
        'issues.canonical_issue_id can only change via apply_lineage_event()');
END;

-- Clean the intent row right after the update — the trigger is AFTER so it
-- still sees the row during the pre-update check.
CREATE TRIGGER issues_canonical_clear_intent
AFTER UPDATE OF canonical_issue_id ON issues
BEGIN
    DELETE FROM temp._lineage_intent WHERE issue_id = NEW.id;
END;
```

### 2.3 Trigger — PostgreSQL

```sql
CREATE OR REPLACE FUNCTION issues_canonical_guard()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.canonical_issue_id IS DISTINCT FROM OLD.canonical_issue_id THEN
        IF NOT EXISTS (
            SELECT 1 FROM pg_temp._lineage_intent WHERE issue_id = NEW.id
        ) THEN
            RAISE EXCEPTION
              'issues.canonical_issue_id can only change via apply_lineage_event()';
        END IF;
        DELETE FROM pg_temp._lineage_intent WHERE issue_id = NEW.id;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER issues_canonical_guard
BEFORE UPDATE ON issues
FOR EACH ROW EXECUTE FUNCTION issues_canonical_guard();
```

### 2.4 Authoritative reconciliation from the event history

The event log is the source of truth. The reconcile procedure derives the
correct `canonical_issue_id` for every alias:

```python
def reconcile_canonical_pointers():
    with db.transaction(isolation='SERIALIZABLE'):
        aliases = db.execute(select(IssueLineageEvent.alias_issue_id).distinct()).scalars().all()
        for alias_id in aliases:
            latest = db.execute(
                select(IssueLineageEvent)
                .where(IssueLineageEvent.alias_issue_id == alias_id)
                .order_by(IssueLineageEvent.sequence_number.desc())
                .limit(1)
            ).scalar_one()
            correct = None if latest.event_type == 'MERGE_UNDONE' else latest.canonical_issue_id
            # Reconciliation uses the same intent-flag path, so it does not
            # bypass the trigger.
            db.execute(text("INSERT OR IGNORE INTO temp._lineage_intent(issue_id) VALUES (:i)"),
                       {"i": alias_id})
            db.execute(
                update(Issue)
                .where(Issue.id == alias_id)
                .values(canonical_issue_id=correct)
            )
```

Reconciliation is idempotent and safe to run on application startup (bounded
cost: one scan of distinct alias ids).

### 2.5 Consistency tests

```
test_direct_update_to_canonical_blocked_by_trigger            # ORM and raw SQL
test_apply_lineage_event_permits_canonical_update
test_intent_row_cleared_after_single_update
test_reconcile_restores_canonical_from_event_log
test_reconcile_restores_canonical_after_manual_corruption_by_admin
test_reconcile_handles_undone_events_setting_canonical_null
test_reconcile_idempotent_on_repeat_run
test_consistency_check_detects_pointer_vs_log_divergence      # red-flag check
```

A standing nightly consistency test runs:

```sql
SELECT i.id, i.canonical_issue_id AS stored,
       CASE WHEN le.event_type = 'MERGE_UNDONE' THEN NULL
            ELSE le.canonical_issue_id END AS expected
FROM   issues i
LEFT JOIN v_issue_latest_lineage le ON le.alias_issue_id = i.id
WHERE  i.canonical_issue_id IS DISTINCT FROM
       CASE WHEN le.event_type = 'MERGE_UNDONE' THEN NULL
            ELSE le.canonical_issue_id END;
```

Any row returned fails the test; the admin is paged and `reconcile_canonical_pointers()`
is run inside the investigation.

---

## 3. Serialization failures and SQLite busy/snapshot conflicts — bounded retries with re-validation

Every write path that enforces a cross-row invariant (lineage apply,
submission-run takeover, sequence allocation) retries on transient
concurrency errors inside a bounded loop, re-running the full validation each
time.

### 3.1 Policy

| Setting | Value | Reason |
|---|---|---|
| Max attempts | 5 | Empirically covers the longest contention window observed in the planned load (≤ 3 concurrent writers). |
| Base backoff | 25 ms | Below human-perceptible latency. |
| Backoff shape | Exponential + jitter: `delay = base * (2**attempt) * uniform(0.5, 1.5)` | Avoids thundering-herd on shared contention. |
| Cap per attempt | 400 ms | Keeps total worst case ≈ 1 s. |
| Overall ceiling | Raise `RetryExhausted` after attempt 5 | Caller surfaces this to the faculty UI as "Please retry in a moment" (the operation never partially commits because each attempt runs in its own transaction). |

### 3.2 Which errors retry

Retry only on well-known transient errors:

- SQLite: `sqlite3.OperationalError` whose `str(exc)` contains `"database is locked"` or `"database table is locked"`; `"SQLITE_BUSY"` / `"SQLITE_BUSY_SNAPSHOT"` surfaced by SQLAlchemy.
- PostgreSQL: SQLSTATE `40001` (serialization_failure) and `40P01` (deadlock_detected).
- SQLAlchemy equivalents: `sqlalchemy.exc.OperationalError` wrapping either of the above.

Everything else (integrity error, validation error, our own rejection
exceptions) propagates immediately.

### 3.3 Re-validation on every retry

Lineage validation must re-read the latest event for the alias INSIDE each
retry, because another transaction may have changed the state:

```python
RETRYABLE = (sqlite3.OperationalError, psycopg.errors.SerializationFailure,
             psycopg.errors.DeadlockDetected, sqlalchemy.exc.OperationalError)

def _is_retryable(exc) -> bool:
    msg = str(exc).lower()
    return (
        "database is locked" in msg
        or "sqlite_busy" in msg
        or "serialization" in msg
        or "deadlock detected" in msg
    )

def apply_lineage_event_with_retries(event_type, alias_id, canonical_id, **kw):
    import random, time
    last_exc = None
    for attempt in range(5):
        try:
            with db.transaction(isolation='SERIALIZABLE'):
                latest = _latest_event_for(alias_id)           # re-read every attempt
                _validate_transition(event_type, latest,
                                      alias_id, canonical_id)
                _check_cycle_and_depth(alias_id, canonical_id)
                seq = _allocate_sequence('issue_lineage_events')
                _insert_lineage_event(event_type, alias_id,
                                       canonical_id, seq, **kw)
                _set_canonical_via_intent(alias_id, canonical_id, event_type)
            return
        except Exception as exc:
            if attempt < 4 and isinstance(exc, RETRYABLE) and _is_retryable(exc):
                last_exc = exc
                delay = min(0.4, 0.025 * (2 ** attempt)) * random.uniform(0.5, 1.5)
                time.sleep(delay)
                continue
            raise
    raise RetryExhausted(cause=last_exc)
```

Validation is NOT cached between attempts; the rollback of attempt N discards
any derived view of the state.

### 3.4 Same policy, other write paths

- **Submission-run takeover.** The compare-and-swap `UPDATE submission_runs
  SET outcome='crashed' WHERE lease_expires_at < now AND finished_at IS NULL`
  retries up to 3 times on SQLITE_BUSY / 40001; on retry it re-reads
  `lease_expires_at` and rechecks the race, because another worker may have
  renewed the lease or already taken over.
- **Sequence allocation.** Retries alone, up to 5 attempts, but is called
  from inside the lineage-apply transaction, so its retries are nested within
  the outer retry.
- **Reconcile canonical pointers.** Runs at startup and admin-triggered;
  retries up to 3 times on transient errors, re-reads the aliases set at the
  start of each attempt.

### 3.5 Tests

```
test_retries_on_sqlite_busy_then_succeeds
test_retries_on_pg_serialization_failure_then_succeeds
test_does_not_retry_on_integrity_error
test_does_not_retry_on_our_rejection_exception
test_validation_rerun_each_retry_detects_concurrent_state_change
test_retry_backoff_bounded_total_under_one_second
test_retry_exhausted_raises_RetryExhausted_without_partial_commit
test_takeover_retries_then_skips_when_lease_renewed_concurrently
test_sequence_allocation_retries_within_outer_transaction
```

These three safeguards are incorporated into the Phase 0 specification; no code
is written for them in Phase 0 beyond this spec.
