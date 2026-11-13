# B6.1: Evaluation Harness and Run Ledger

## Goal

Create repeatable evaluation runs that report execution accuracy, semantic
result match, latency, retry, token/cost accounting and failure categories.

## Evaluation contract

```text
suite: saas_gold_30
cases: 30
primary metric: semantic_result_match
secondary metrics:
  execution_accuracy
  strict_result_match_diagnostic
  avg_latency_ms
  p95_latency_ms
  retry_count
  total_tokens
  estimated_cost_usd
failure taxonomy
```

Strict matching remains diagnostic only. Semantic result match is the primary
quality metric.

## Run artifacts

Each run writes:

```text
cases-<run-id>.jsonl
summary-<run-id>.json
sql-audit-<run-id>.jsonl
latest-summary.json
```

Every case records:

```text
run_id, case_id, category, prompt, mode
execution_success, strict_match, semantic_match
failure_category
latency_ms, retry_count, row_count
sql_error_type, error, generated_sql, tables
LLM calls/failures/retries, tokens, cost configuration
```

## Failure taxonomy

```text
provider_failure
planner_failure
sql_generation_failure
sql_operational_failure
sql_safety_or_permission
semantic_mismatch
shape_or_alias_variation
unknown_failure
none
```

## Commands

```powershell
# Deterministic fixture baseline
python -m evals.run_evaluation --mode fixture `
  --baseline evals\baselines\fixture_30.json

# Real model; requires provider configuration
python -m evals.run_evaluation --mode real
```

For real runs, cost is calculated only when these variables are configured:

```powershell
$env:DEEPSEEK_INPUT_COST_PER_MILLION = "<price>"
$env:DEEPSEEK_OUTPUT_COST_PER_MILLION = "<price>"
```

Unknown usage or unconfigured prices are reported as unavailable, not treated
as a proven zero-cost result.

## Verified fixture baseline

```text
total: 30
execution accuracy: 1.0
semantic result match: 1.0
strict match diagnostic: 1.0
average latency: 9.74 ms
P95 latency: 14.15 ms
retries: 0
usage observed: false
failure taxonomy: none=30
```

Fixture mode measures graph/execution regression only. It does not measure real
model quality or token cost.

## Tests

```text
usage accounting: pass
failure taxonomy: pass
ledger/summary generation: pass
baseline regression detection: pass
```

## Remaining B6.2 scope

- Run-context/trace IDs across API and graph stages.
- Correlate SQL audit, tool calls and run ledger.
- Human review or LLM-as-Judge workflow.
- At least three concrete failure-case analyses.
- Final B6 report and interview-ready observability story.
