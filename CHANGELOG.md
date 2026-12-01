# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
semantic versioning.

## [0.1.2] - 2026-12-01

### Fixed

- Assign unique, stable Streamlit keys to Plotly charts rendered for stored and
  live chat turns.
- Prevent `StreamlitDuplicateElementId` when multiple turns display charts with
  the same parameters.

### Added

- Regression test covering two repeated analysis turns with identical chart data.

### Verification

- 137/137 unit and integration tests.

## [0.1.1] - 2026-12-01

### Fixed

- Render the final agent answer immediately after a Streamlit chat turn instead
  of waiting for a page rerun.

### Added

- UI regression test that verifies the completed turn displays its final answer.

### Verification

- 136/136 unit and integration tests.

## [0.1.0] - 2026-11-28

### Added

- Public Apache-2.0 open-source release.
- Text2SQL agent with catalog grounding, read-only SQL validation, bounded
  repair, confidence review, AST access control and correlated audit.
- Deterministic MRR forecasting, churn anomaly detection, regional anomaly scan
  and MRR attribution.
- Ordered multi-analysis with partial success and failed-action continuation.
- FastAPI NDJSON streaming, Streamlit evidence UI, SQLite Checkpoint recovery,
  bounded context and user-scoped long-term memory.
- Runtime result verification with `contract_consistent`, `needs_review` and
  `inconsistent` states.
- Gold evaluation ledger, trace correlation, Human Review and controlled
  failure cases.
- Registry-backed data sources and default-off MCP/pgvector adapter boundaries.
- Local launcher, Docker Compose configuration, architecture docs and automated
  CI checks.
- Contribution guide, security policy, Code of Conduct and issue/PR templates.

### Verification

- 135/135 unit and integration tests.
- 30/30 Gold Questions with semantic result match.
- 5/5 analysis cases.
- 6/6 routing cases.
- 6/6 streaming cases.
- 12/12 SQL Guard cases.

### Known limitations

- The verified runtime uses synthetic data and local SQLite.
- MCP and PostgreSQL/pgvector are not deployed in the verified environment.
- Cache, rate limiting and observability are process-local or file-based.
- Forecasting, anomaly detection and attribution have the limitations documented
  in the README and component reports.
