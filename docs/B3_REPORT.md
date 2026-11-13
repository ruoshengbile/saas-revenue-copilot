# B3: SQL Reliability and Safety

## Goal

Make the Text2SQL agent safe to run against a read-only analytics database and
able to recover from correctable SQL errors.

## Implemented

### 1. Read-only SQL guard

`agent/sql_guard.py` rejects:

- INSERT / UPDATE / DELETE
- DROP / ALTER / CREATE / TRUNCATE
- PRAGMA / ATTACH / DETACH / VACUUM
- multiple SQL statements

It allows a single SELECT or WITH...SELECT query, including a trailing
semicolon and semicolons inside string literals.

Verified cases:

```text
12/12 dangerous/safe SQL cases passed
```

### 2. Error classification

`agent/sql_errors.py` classifies execution failures:

| Category | Recovery |
|---|---|
| missing table | retry with new table |
| missing column | retry |
| syntax error | retry |
| timeout | abort |
| locked database | abort |
| security / permission | surface to user |
| unknown | retry |

### 3. Repair loop

```text
execute_sql
→ success: END
→ retryable error: repair_sql
→ generate_sql
→ execute_sql
→ max 2 repairs
→ END
```

`repair_sql` sends the question, failed SQL, and database error back to the
planner. Repaired SQL must pass the read-only guard and catalog table
validation again.

### 4. LLM provider resilience

Transient timeout / connection / 429 / 5xx errors are retried with short
exponential backoff. Authentication errors fail fast. If the planner or repair
provider is unavailable, the graph returns a clear error and does not execute
SQL.

### 5. Confidence review

The optional rule-based gate checks:

- grouping question without GROUP BY
- time-series wording without time grouping
- time-window wording without a date filter
- `SELECT *`
- no selected tables

Run a reviewed question:

```powershell
python -m agent.llm_text2sql --review "Show monthly MRR by plan"
```

Review actions support approve, edit, and reject. Rejected SQL is not executed.

### 6. SQL audit

Every execution is appended to:

```text
data/audit/sql_audit.jsonl
```

Each record contains:

- timestamp
- question
- SQL
- status
- row count
- duration
- retry count
- error type / message

Result bodies are not logged.

## Verification

```text
unit tests: 12/12 passed
dangerous SQL cases: 12/12 passed
fake Gold baseline: 30/30 passed
```

## Known limitations

- Confidence gate is rule-based, not an LLM judge.
- Audit logging is local JSONL, not an external audit service.
- No circuit breaker or fallback provider yet.
- The confidence gate is opt-in for CLI review; default Gold evaluation runs
  without interactive prompts.
