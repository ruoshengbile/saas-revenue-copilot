# SaaS Revenue & Retention Copilot v0.1.2

Patch release for chart rendering stability.

## Fixed

- Plotly charts now receive unique stable keys for every stored message and live
  turn.
- Repeated analyses or identical chart data no longer trigger
  `StreamlitDuplicateElementId`.
- Historical and current message charts can coexist on the same page.

## Added

- UI regression test covering repeated analysis turns with the same chart data.

## Verification

```text
137/137 unit and integration tests
30/30 Gold Questions with semantic result match
5/5 analysis cases
6/6 routing cases
6/6 streaming cases
12/12 SQL Guard cases
3/3 controlled failures
```

## Upgrade

Restart `scripts/run_dev.ps1` or refresh the Streamlit page after updating.
