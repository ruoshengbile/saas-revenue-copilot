# B4.2: Churn Anomaly Detection

## Goal

Detect an abnormal churn period without relying on the known July 2026 label
at runtime. The detector must preserve zero-churn periods, explain its score,
and remain comparable with a simple statistical baseline.

## OpenChatBI reference boundary

The implementation borrows these contracts from the reference analysis
modules:

- A continuous series is required; missing count periods become zero.
- Only earlier points form the historical baseline.
- MAD supplies a robust noise scale instead of raw standard deviation.
- Results include direction, score, severity and the affected interval.
- Analysis failure returns a structured unavailable/error result.

The own-project implementation intentionally omits the external forecasting
service, block forecasting and hysteresis segmentation. A rolling monthly
baseline is sufficient for the first SaaS MVP.

## Input and data flow

```text
SQLite churn_events + accounts
  -> sparse (period, churn_events) rows
  -> Python calendar spine with zero-filled periods
  -> trailing detection window
  -> rolling median/MAD score against prior history
  -> anomalous intervals + baseline comparison
```

The source contract records:

- table and region dimension
- raw non-zero periods and zero-filled periods
- full data window, historical window and detection window
- per-period expected value, MAD, sigma, z-score and baseline band

## Scoring

For each period in the detection window:

```text
expected = median(previous 12 periods)
MAD = median(abs(value - expected))
robust sigma = 1.4826 * MAD
effective sigma = max(robust sigma, sqrt(expected), 1)
z = (actual - expected) / effective sigma
```

The unit noise floor avoids infinite scores when historical churn counts are
mostly zero. A period is anomalous at `abs(z) >= 3.5`.

Severity mapping:

| Absolute z-score | Severity |
|---|---|
| 3.5 to <4.5 | Medium |
| 4.5 to <6.0 | High |
| 6.0 or more | Critical |

The same windows are also scored with rolling mean + 3 standard deviations.
This baseline is reported for comparison and does not control the primary
decision.

## Duration-aware score

Statistical deviation and persistence are kept as separate evidence:

```text
base score = min(abs(z) / (2 * threshold), 1)
duration boost = min((consecutive periods - 1) * 0.1, 0.2)
adjusted score = min(base score + duration boost, 1)
```

Each point retains `base_score`, `duration_boost` and `adjusted_score`. The
top-level score uses the adjusted peak, while the original z-score and base
score remain available for diagnosis. A one-period `z=7` spike still outranks
a three-period `z=4` run, but the latter gains `0.2` because its impact
persists.

## Verified result

Detection window: 2025-10 through 2026-09.

```text
2026-07 APAC: actual=7, expected=0, z=7.00, base=1.0,
               duration_boost=0.0, adjusted=1.0, severity=Critical
Dominant direction: rise
MAD flags: 2026-07
Rolling mean + 3-sigma flags: 2026-06, 2026-07
Overlap: 2026-07
```

The baseline's extra June flag shows why the sparse-count case benefits from
robust noise handling: one isolated event inflates the standard deviation
enough to make the threshold tiny, while MAD retains the July multi-event
signal as the distinctive period.

The July daily calendar is also validated: 31 rows, 7 events and 24
zero-churn days.

## Commands

```powershell
python -m agent.analysis.anomaly --report
python -m agent.analysis.anomaly --frequency daily `
  --start-date 2026-07-01 --end-date 2026-07-31
python evals\validate_analysis_cases.py
python evals\validate_gold_questions.py
python -m unittest discover -s tests -v
```

## Verification

```text
unit tests: 22/22
analysis cases: 3/3
Gold SQL validation: 30/30
```

## Limitations

- The first detector focuses on monthly churn-event counts. Very sparse daily
  counts need event-window aggregation before a daily flag is useful.
- It has no learned seasonality or holiday effects.
- The threshold and noise floor are fixed policy constants, not tuned per
  tenant.
- Duration is measured only for consecutive periods flagged by the detector;
  it does not infer an unobserved anomaly gap.
- It is not yet exposed through the main agent's `data_analysis` tool; that is
  B4.4 scope.
