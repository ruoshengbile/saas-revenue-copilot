# B6: Evaluation and Observability

## Completion

```text
B6.1 Gold evaluation harness and RunLedger  complete
B6.2 tracing, Human Review and failures     complete
```

## Evaluation

- 30 Gold cases, semantic result match is the primary metric.
- Per-run JSONL ledger, summary JSON and independent SQL audit.
- Execution accuracy, semantic match, strict diagnostic, latency, retry,
  token/cost accounting and failure taxonomy.
- Baseline regression comparison.

Fixture baseline:

```text
30/30 execution
30/30 semantic
30/30 strict diagnostic
average latency 9.74 ms
P95 latency 14.15 ms
```

Fixture results validate the harness and execution path, not real-model quality.
Real-model runs use `--mode real` and provider-reported usage.

## Observability

- `request_id` correlates stream events, history and SQL audit.
- Trace payloads omit full result rows.
- Per-thread trace endpoint supports debugging.
- Tool failures and provider failures are classified separately.

## Review and failures

- Human review packet and decision ledger are implemented.
- Three controlled failures cover semantic, SQL generation and provider errors.
- Each failure includes root cause and remediation.

## Verification

```text
unit and integration tests: 82/82
Gold fixture evaluation:    30/30
analysis cases:              4/4
routing cases:               4/4
streaming cases:             4/4
controlled failures:         3/3
catalog validation:          pass
SQL guard:                  12/12
pip check:                   pass
```
