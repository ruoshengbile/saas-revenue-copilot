# Runtime Result Verification

Status: implemented and tested.

## Purpose

The runtime verifier adds a deterministic check between tool execution and turn
persistence. It answers a narrower question than an LLM judge:

> Does the tool output satisfy the contracts and invariants that can be checked
> from the normalized request, SQL AST, result shape and structured analysis
> evidence?

The verifier never changes SQL, analysis values or the rendered answer. It also
cannot upgrade a result to `verified` when no independent production truth
source exists.

## Graph position

```text
route_request
  -> text2sql / data_analysis / unsupported
  -> verify_result
  -> record_turn
  -> final
```

`verify_result` returns a separate `verification_result` object. The existing
turn status remains unchanged:

- `success`: the requested tool path completed.
- `partial_success`: some analyses succeeded and some failed.
- `error`: the tool path failed.

## Verification statuses

| Status | Meaning |
|---|---|
| `contract_consistent` | Available deterministic contracts passed; no independent truth comparison was made |
| `needs_review` | Evidence is incomplete, a contract is ambiguous, or only part of the workflow succeeded |
| `inconsistent` | A critical contract check failed |
| `not_applicable` | No supported tool result needed verification |
| `verified` | Reserved for a future independent metric/reference comparison; not emitted today |

The verifier deliberately cannot produce `verified`. Calling structural
consistency “verified” would overstate what the evidence proves.

## Text2SQL checks

- execution status succeeded;
- columns, rows and `row_count` are internally consistent;
- at least one catalog table was identified;
- SQL parses as a `SELECT`/Union AST;
- the question maps to a supported metric contract;
- metric formula markers match the AST, such as
  `SUM(subscriptions.mrr_amount)` for MRR;
- result aliases match the expected metric where possible;
- grouping and `LIMIT` requirements are present when the question asks for
  them;
- MRR “as of” queries reference both `start_date` and `end_date`;
- explicit time scopes have SQL date literals;
- the rendered answer references the expected result metric.

The `COUNT(*) AS mrr` failure is rejected because it lacks
`SUM(subscriptions.mrr_amount)` and active-subscription date columns.

## Analysis checks

### Forecast

- requested horizon equals forecast length;
- periods are unique and monthly-contiguous;
- values are finite;
- the backtest has non-empty train/test partitions and finite MAPE.

### Anomaly

- result region matches the normalized request;
- point count matches the reported detection window;
- score and threshold are finite and valid.

### Regional anomaly scan

- scanned region population is valid;
- successful-region count is bounded;
- every incident has a scanned region, period and finite score.

### Attribution

- source dates match the request;
- every requested dimension is present;
- the reconciliation report is valid;
- the net delta is finite.

Reconciled arithmetic is not causal proof. Churn reasons remain supporting
signals and are not added to dimension deltas.

## Streaming contract

The verifier emits one additional event before `final`:

```text
analysis flow:
route -> step -> analysis -> verification -> final

Text2SQL flow:
route -> step -> sql -> rows -> verification -> final

partial failure:
route -> step -> analysis -> ... -> error -> verification -> final
```

The `verification` event contains:

```text
status
summary
checks
evidence_refs
limitations
```

The same summary and checks are stored in turn history, and the final event
includes the full verification report.

## Evidence boundaries

The verifier proves internal contract consistency, not universal business truth.
The following remain limitations:

- no independent production metric service is queried;
- database freshness and completeness are not independently certified;
- forecast outcomes cannot be proven;
- anomaly significance remains statistical;
- attribution remains association, not causal proof;
- generic Text2SQL questions outside the recognized metric contracts return
  `needs_review`.

## Implementation

- `agent/verification.py`
- `agent/main_agent.py`
- `agent/streaming.py`
- `ui/app.py`
- `tests/test_verification.py`

Run focused tests:

```powershell
python -m unittest tests.test_verification -v
python -m unittest tests.test_main_agent tests.test_streaming tests.test_api -v
```
