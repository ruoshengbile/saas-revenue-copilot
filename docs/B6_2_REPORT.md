# B6.2: Tracing, Human Review and Failure Analysis

## Goal

Correlate one user request across API events, Graph execution, SQL audit and
review evidence, while analyzing concrete failure types rather than reporting
only aggregate pass rates.

## Request trace

Each `/chat/stream` request now receives:

```text
request_id
thread_id
user_id
```

The response returns `X-Request-ID` and `X-Thread-Id`. The request ID is used as
the stream turn ID, so event IDs, SQL audit records and history records can be
joined directly.

Trace records are written to:

```text
data/observability/traces.jsonl
```

Endpoint:

```text
GET /observability/traces/{thread_id}
```

Trace events retain route, SQL, columns, row count, analysis action and errors.
Full result rows are intentionally omitted to avoid duplicate storage.

## SQL and tool audit

SQL audit records now include:

```text
request_id, user_id, thread_id, tool_name
```

The Text2SQL graph receives those fields from the main Agent and writes them
during each execution attempt.

## Human review

Human review workflow:

```powershell
python -m evals.review_analysis --prepare
python -m evals.review_analysis `
  --case-id analysis-forecast `
  --reviewer "<name>" `
  --decision approve `
  --notes "Evidence and assumptions are clear."
```

Outputs:

```text
data/reviews/pending_reviews.json
data/reviews/reviews.jsonl
```

The rubric covers traceable evidence, explicit metric/window, visible
uncertainty and business-result consistency. LLM-as-Judge remains an optional
future extension; this stage uses a real human-review workflow.

## Controlled failure analysis

Three reproducible failures are injected strictly for evaluation:

| Case | Category | Root cause | Fix |
|---|---|---|---|
| f01 | `semantic_mismatch` | Count was labelled as MRR | Enforce metric formula and semantic review |
| f02 | `sql_generation_failure` | Nonexistent column generated | Catalog validation plus bounded repair feedback |
| f03 | `provider_failure` | Planner failed before SQL | Separate provider retry from SQL repair; no Gold fallback |

Run:

```powershell
python -m evals.run_failure_cases
```

Artifacts:

```text
data/eval/failure-review/failures.jsonl
data/eval/failure-review/failure-review.md
```

## Verification

```text
controlled failure classifications: 3/3
trace round-trip: pass
SQL audit correlation: pass
human review prepare/submit: pass
```

## Limitations

- Traces are local JSONL, not an OpenTelemetry backend.
- No authentication exists for user and thread identifiers.
- Human review is operator-driven, not an LLM judge.
- Trace retention and PII masking require production hardening.
