# B4.3: MRR Drop Attribution

## Goal

Explain the August-to-September 2026 MRR drop by plan, region and sales rep.
The result must be additive within each dimension, preserve the SQL/data
window, and identify a small set of root-cause elements without treating a
Gold SQL query as a production fallback.

## OpenChatBI reference boundary

OpenChatBI exposes `adtributor_drilldown` through its analysis agent. Its input
is a melted dimension table containing expected and actual values; its output
contains ranked dimensions, root-cause elements, coverage and narratives.

The reference uses an Adtributor-style surprise/explanatory-power calculation.
Our first SaaS implementation intentionally uses exact MRR snapshot deltas:

- It is deterministic and easy to reconcile.
- Every dimension can be checked against the same net MRR change.
- It avoids adding a Pandas/NumPy dependency solely for this MVP.
- It preserves the reference result concepts: `root_causes`,
  `ranked_dimensions`, dimension details and status.

## Input and output contract

Input:

```text
baseline_date = 2026-08-31
current_date  = 2026-09-30
dimensions    = plan, region, sales_rep
issue_type    = drop
```

Output:

```text
net_delta
root_causes
ranked_dimensions
primary_dimension
dimension_details
reconciliation
source
```

Each element contains baseline MRR, current MRR, delta, direction,
contribution share and net-change share. Each dimension retains its source SQL.

## Formula

```text
active_mrr(snapshot) = SUM(subscriptions.mrr_amount)
  where start_date <= snapshot
    and (end_date is null or end_date > snapshot)

element_delta = current_mrr - baseline_mrr
dimension_delta = SUM(element_delta)
```

Within a dimension, the element deltas reconcile exactly to the net MRR
change. Root causes are the largest elements in the requested direction until
their absolute deltas cover at least 70% of the net movement.

Dimensions are ranked by primary-driver concentration:

```text
primary_driver_share = abs(primary_driver_delta) / abs(net_delta)
```

## Verified result

```text
MRR: 211,355 -> 181,335
Net delta: -30,020

plan:
  Enterprise: -29,446, 98.1% of net drop
region:
  Europe: -20,947
  North America: -14,548
  root-cause coverage: 118.2% because +5,475 is offset elsewhere
sales rep:
  Sales Rep 14: -13,623
  Sales Rep 09: -7,499
  root-cause coverage: 70.4%
```

Ranking: `plan > region > sales_rep`. The plan dimension is most concentrated,
with Enterprise alone explaining nearly the entire net decline.

## Status and failure paths

- `success`: requested direction matches the net movement and root causes exist.
- `no_anomaly_direction`: the requested direction does not match the data.
- `no_root_cause`: direction matches but no element exceeds the root-cause path.
- `error`: missing database, invalid dates, unsupported dimension or SQL failure.

Missing database paths return a structured error and do not create an empty
database.

## Commands

```powershell
python -m agent.analysis.attribution --report
python -m agent.analysis.attribution --dimensions plan region
python evals\validate_analysis_cases.py
python -m unittest tests.test_attribution -v
```

## Limitations

- Contributions are associations, not causal proof.
- Plan, region and sales rep are overlapping cuts of the same accounts. Never
  sum root causes across dimensions.
- The current version handles absolute MRR, not derived ratio metrics.
- It attributes MRR changes at snapshots; account-level churn/expansion
  drilldown remains a later enhancement.
