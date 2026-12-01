# SaaS Revenue & Retention Copilot v0.1.1

Patch release for the public v0.1.0 package.

## Fixed

- The Streamlit chat interface now renders the final agent answer immediately
  after a turn completes.
- Previously, the final answer was stored in session state but was not visible
  until a later page rerun.

## Added

- UI regression coverage for immediate final-answer rendering.

## Verification

```text
136/136 unit and integration tests
30/30 Gold Questions with semantic result match
5/5 analysis cases
6/6 routing cases
6/6 streaming cases
12/12 SQL Guard cases
3/3 controlled failures
```

## Upgrade

Refresh the browser after updating the local checkout. For an existing API
process, restart `scripts/run_dev.ps1` so the API version and UI changes are
loaded.
